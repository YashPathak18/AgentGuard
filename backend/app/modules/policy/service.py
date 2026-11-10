from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import (
    BusinessRuleViolationError,
    EntityNotFoundError,
    PermissionDeniedError,
)
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.policy.engine import PolicyContext, PolicyDecision, PolicyEngine
from backend.app.modules.policy.models import Policy, PolicyRule
from backend.app.modules.policy.repository import PolicyRepository
from backend.app.modules.policy.schemas import (
    PolicyCreateRequest,
    PolicySimulateRequest,
    PolicySimulateResponse,
    PolicyUpdateRequest,
)
from backend.app.modules.tools.repository import ToolRepository


def canonical_policy_hash(default_action: str, rules: List[Dict[str, Any]]) -> str:
    """Computes deterministic SHA-256 hash of a policy specification."""
    normalized_rules = []
    for r in rules:
        normalized_rules.append({
            "name": r.get("name"),
            "action": r.get("action"),
            "reason_code": r.get("reason_code"),
            "conditions": r.get("conditions", []),
        })
    payload = {
        "default_action": default_action,
        "rules": normalized_rules,
    }
    canonical_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


class PolicyService:
    @classmethod
    async def create_policy(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        data: PolicyCreateRequest,
        actor: User,
    ) -> Policy:
        next_ver = await PolicyRepository.get_next_version(session, project_id, data.name)

        policy = Policy(
            project_id=project_id,
            name=data.name,
            description=data.description,
            version=next_ver,
            status="draft",
            default_action=data.default_action,
            created_by_user_id=actor.id,
        )

        for idx, r in enumerate(data.rules):
            rule_obj = PolicyRule(
                rule_index=idx,
                name=r.name,
                description=r.description,
                action=r.action,
                reason_code=r.reason_code,
                conditions=r.conditions,
            )
            policy.rules.append(rule_obj)

        policy = await PolicyRepository.create(session, policy)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="policy.created",
            target_type="policy",
            target_id=str(policy.id),
            project_id=project_id,
            payload={
                "name": policy.name,
                "version": policy.version,
                "default_action": policy.default_action,
                "rules_count": len(policy.rules),
            },
        )
        await session.commit()
        await session.refresh(policy)
        return policy

    @classmethod
    async def update_policy(
        cls,
        session: AsyncSession,
        policy_id: uuid.UUID,
        data: PolicyUpdateRequest,
        actor: User,
    ) -> Policy:
        policy = await PolicyRepository.get_by_id(session, policy_id)
        if not policy:
            raise EntityNotFoundError("Policy not found")

        if policy.status == "published":
            raise BusinessRuleViolationError(
                "Published policies are immutable. Create a new policy version instead."
            )

        if data.name is not None:
            policy.name = data.name
        if data.description is not None:
            policy.description = data.description
        if data.default_action is not None:
            policy.default_action = data.default_action

        if data.rules is not None:
            policy.rules.clear()
            for idx, r in enumerate(data.rules):
                rule_obj = PolicyRule(
                    rule_index=idx,
                    name=r.name,
                    description=r.description,
                    action=r.action,
                    reason_code=r.reason_code,
                    conditions=r.conditions,
                )
                policy.rules.append(rule_obj)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="policy.updated",
            target_type="policy",
            target_id=str(policy.id),
            project_id=policy.project_id,
            payload={
                "name": policy.name,
                "version": policy.version,
                "default_action": policy.default_action,
                "rules_count": len(policy.rules),
            },
        )
        await session.commit()
        await session.refresh(policy)
        return policy

    @classmethod
    async def publish_policy(
        cls,
        session: AsyncSession,
        policy_id: uuid.UUID,
        actor: User,
        is_owner_or_admin: bool,
    ) -> Policy:
        if not is_owner_or_admin:
            raise PermissionDeniedError("Only project owners or administrators can publish policies")

        policy = await PolicyRepository.get_by_id(session, policy_id)
        if not policy:
            raise EntityNotFoundError("Policy not found")

        if policy.status == "published":
            return policy

        # Gather active tools in project to validate predicates
        tools = await ToolRepository.list_for_project(session, policy.project_id)
        known_tools = {t.name for t in tools}

        # Validate policy rules
        rules_dict = [
            {
                "name": r.name,
                "action": r.action,
                "reason_code": r.reason_code,
                "conditions": r.conditions,
            }
            for r in policy.rules
        ]
        policy_spec = {
            "default_action": policy.default_action,
            "rules": rules_dict,
        }

        errors = PolicyEngine.validate_policy_rules(policy_spec, known_tools=known_tools)
        if errors:
            raise BusinessRuleViolationError(f"Policy validation failed: {'; '.join(errors)}")

        cfg_hash = canonical_policy_hash(policy.default_action, rules_dict)

        policy.status = "published"
        policy.published_at = datetime.now(timezone.utc)
        policy.published_by_user_id = actor.id
        policy.config_hash = cfg_hash

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="policy.published",
            target_type="policy",
            target_id=str(policy.id),
            project_id=policy.project_id,
            payload={
                "name": policy.name,
                "version": policy.version,
                "config_hash": cfg_hash,
                "rules_count": len(policy.rules),
            },
        )
        await session.commit()
        await session.refresh(policy)
        return policy

    @classmethod
    async def simulate_policy(
        cls,
        session: AsyncSession,
        policy_id: uuid.UUID,
        req: PolicySimulateRequest,
    ) -> PolicySimulateResponse:
        policy = await PolicyRepository.get_by_id(session, policy_id)
        if not policy:
            raise EntityNotFoundError("Policy not found")

        rules_dict = [
            {
                "name": r.name,
                "action": r.action,
                "reason_code": r.reason_code,
                "conditions": r.conditions,
            }
            for r in policy.rules
        ]
        policy_spec = {
            "default_action": policy.default_action,
            "rules": rules_dict,
        }

        ctx = PolicyContext(
            tool_name=req.tool_name,
            tool_version=req.tool_version,
            is_side_effect=req.is_side_effect,
            arguments=req.arguments,
            session_tainted=req.session_tainted,
            has_untrusted_argument=req.has_untrusted_argument,
        )

        decision = PolicyEngine.evaluate(policy_spec, ctx)

        return PolicySimulateResponse(
            action=decision.action,
            reason_code=decision.reason_code,
            matched_rule=decision.matched_rule,
            description=decision.description,
            is_error=decision.is_error,
            error_details=decision.error_details,
        )
