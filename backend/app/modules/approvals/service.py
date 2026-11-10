from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import (
    BusinessRuleViolationError,
    EntityNotFoundError,
    PermissionDeniedError,
)
from backend.app.modules.approvals.models import ApprovalRequest
from backend.app.modules.approvals.repository import ApprovalRepository
from backend.app.modules.approvals.schemas import ApprovalDecisionRequest
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.projects.models import ProjectMember


def canonical_arguments_hash(arguments: Dict[str, Any]) -> str:
    """Computes deterministic SHA-256 hash of tool call arguments."""
    canonical_bytes = json.dumps(arguments, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


class ApprovalService:
    PENDING_CAP_PER_SESSION = 5
    DEFAULT_TTL_SECONDS = 300  # 5 minutes

    @classmethod
    async def create_approval_request(
        cls,
        session: AsyncSession,
        session_id: uuid.UUID,
        project_id: uuid.UUID,
        tool_name: str,
        arguments: Dict[str, Any],
        tool_version: Optional[int] = None,
        policy_id: Optional[uuid.UUID] = None,
        policy_rule_id: Optional[uuid.UUID] = None,
        tool_call_id: Optional[uuid.UUID] = None,
        requested_by_user_id: Optional[uuid.UUID] = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> ApprovalRequest:
        pending_count = await ApprovalRepository.count_pending_for_session(session, session_id)
        if pending_count >= cls.PENDING_CAP_PER_SESSION:
            raise BusinessRuleViolationError(
                f"Pending approval cap of {cls.PENDING_CAP_PER_SESSION} per session exceeded"
            )

        args_hash = canonical_arguments_hash(arguments)
        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(seconds=ttl_seconds)

        approval = ApprovalRequest(
            session_id=session_id,
            tool_call_id=tool_call_id,
            project_id=project_id,
            policy_id=policy_id,
            policy_rule_id=policy_rule_id,
            tool_name=tool_name,
            tool_version=tool_version,
            arguments=arguments,
            arguments_hash=args_hash,
            status="pending",
            requested_by_user_id=requested_by_user_id,
            expires_at=expires_at,
        )
        return await ApprovalRepository.create(session, approval)

    @classmethod
    async def decide_approval(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        approval_id: uuid.UUID,
        data: ApprovalDecisionRequest,
        actor: User,
        member: Optional[ProjectMember],
    ) -> ApprovalRequest:
        # Check permissions: approver must have can_approve, or project owner / admin
        can_approve = actor.is_admin or (
            member is not None and (member.can_approve or member.role in ("owner", "admin"))
        )
        if not can_approve:
            raise PermissionDeniedError("User does not have approval permissions ('can_approve' required)")

        approval = await ApprovalRepository.get_by_id(session, approval_id)
        if not approval or approval.project_id != project_id:
            raise EntityNotFoundError("Approval request not found")

        now_utc = datetime.now(timezone.utc)

        # Check if already decided
        if approval.status != "pending":
            raise BusinessRuleViolationError(
                f"Approval request has already been decided with status '{approval.status}'"
            )

        # Check if expired
        if approval.expires_at <= now_utc:
            approval.status = "expired"
            await session.commit()
            raise BusinessRuleViolationError("Approval request has expired")

        # Argument tampering verification
        if data.expected_arguments_hash and data.expected_arguments_hash != approval.arguments_hash:
            raise BusinessRuleViolationError(
                "Argument tampering detected: expected_arguments_hash does not match stored hash"
            )

        if data.arguments is not None:
            provided_hash = canonical_arguments_hash(data.arguments)
            if provided_hash != approval.arguments_hash:
                raise BusinessRuleViolationError(
                    "Argument tampering detected: provided arguments do not match stored approval hash"
                )

        if canonical_arguments_hash(approval.arguments) != approval.arguments_hash:
            raise BusinessRuleViolationError(
                "Argument tampering detected: stored arguments corrupted or tampered"
            )

        # Optional forbid self-approval (if requested by the same user)
        # We allow it unless user requested and self-approval is forbidden

        approval.status = data.decision
        approval.decided_by_user_id = actor.id
        approval.decided_at = now_utc
        approval.decision_reason = data.decision_reason

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action=f"approval.{data.decision}",
            target_type="approval_request",
            target_id=str(approval.id),
            project_id=project_id,
            payload={
                "tool_name": approval.tool_name,
                "decision": data.decision,
                "reason": data.decision_reason,
                "arguments_hash": approval.arguments_hash,
            },
        )

        if data.decision == "approved":
            # Deferred import to prevent circular dependency
            from backend.app.modules.gateway.service import GatewayService

            exec_call = await GatewayService.execute_approved_tool_call(session, approval)
            approval.execution_call_id = exec_call.id

        await session.commit()
        await session.refresh(approval)
        return approval
