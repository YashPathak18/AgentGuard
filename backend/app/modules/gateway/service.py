import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid
import jsonschema
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import (
    BusinessRuleViolationError,
    EntityNotFoundError,
    UnauthorizedError,
)
from backend.app.core.logging import redaction_processor
from backend.app.core.tracing import SpanRecorder
from backend.app.modules.approvals.models import ApprovalRequest
from backend.app.modules.approvals.service import ApprovalService
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.gateway.executors.http import (
    HTTPToolExecutor,
    SSRFBlockedException,
)
from backend.app.modules.gateway.executors.mock import (
    MockToolExecutor,
    PathTraversalBlockedException,
)
from backend.app.modules.gateway.executors.python_registered import (
    PythonRegisteredExecutor,
)
from backend.app.modules.gateway.models import (
    ExecutionTraceRecord,
    GatewaySession,
    SecurityEventRecord,
    ToolCallRecord,
)
from backend.app.modules.gateway.repository import (
    ExecutionTraceRepository,
    GatewaySessionRepository,
    SecurityEventRepository,
    ToolCallRepository,
)
from backend.app.modules.gateway.schemas import (
    GatewayExecuteRequest,
    GatewayExecuteResponse,
    GatewaySessionCreateRequest,
)
from backend.app.modules.identity.models import User
from backend.app.modules.policy.engine import PolicyContext, PolicyDecision, PolicyEngine
from backend.app.modules.policy.repository import PolicyRepository
from backend.app.modules.provenance.service import ProvenanceService
from backend.app.modules.tools.models import ToolDefinition
from backend.app.modules.tools.repository import ToolRepository


class GatewayService:
    # Singleton executors
    _mock_executor = MockToolExecutor()
    _python_executor = PythonRegisteredExecutor()
    _http_executor = HTTPToolExecutor()

    @classmethod
    def get_mock_executor(cls) -> MockToolExecutor:
        return cls._mock_executor

    @staticmethod
    def generate_session_token() -> Tuple[str, str, str]:
        """Generates (plaintext_token, token_hash, token_prefix)."""
        raw_secret = secrets.token_hex(24)
        plaintext_token = f"gw_sess_{raw_secret}"
        token_hash = hashlib.sha256(plaintext_token.encode("utf-8")).hexdigest()
        token_prefix = plaintext_token[:16]
        return plaintext_token, token_hash, token_prefix

    @classmethod
    async def create_session(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        data: GatewaySessionCreateRequest,
        actor: User,
    ) -> Tuple[GatewaySession, str]:
        plaintext_token, token_hash, token_prefix = cls.generate_session_token()
        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(seconds=data.ttl_seconds)

        # Policy resolution & validation
        resolved_policy_id = data.policy_id
        if resolved_policy_id:
            pol = await PolicyRepository.get_by_id(session, resolved_policy_id)
            if not pol or pol.project_id != project_id:
                raise EntityNotFoundError("Specified policy not found in project")
            if pol.status != "published":
                raise BusinessRuleViolationError("Only published policies can be attached to gateway sessions")
        elif data.enforcement_mode in ("strict", "audit", "enforce"):
            policies = await PolicyRepository.list_for_project(session, project_id)
            published = [p for p in policies if p.status == "published"]
            if not published:
                raise BusinessRuleViolationError(
                    f"Session enforcement_mode='{data.enforcement_mode}' requires a published policy in the project"
                )
            resolved_policy_id = published[0].id

        gw_session = GatewaySession(
            project_id=project_id,
            agent_id=data.agent_id,
            agent_version_id=data.agent_version_id,
            policy_id=resolved_policy_id,
            approval_mode=data.approval_mode,
            is_tainted=False,
            session_token_hash=token_hash,
            session_token_prefix=token_prefix,
            status="active",
            enforcement_mode=data.enforcement_mode,
            limits=data.limits,
            calls_count=0,
            expires_at=expires_at,
            seed=data.seed,
            created_by_user_id=actor.id,
        )
        gw_session = await GatewaySessionRepository.create(session, gw_session)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="gateway.session_created",
            target_type="gateway_session",
            target_id=str(gw_session.id),
            project_id=project_id,
            payload={
                "enforcement_mode": gw_session.enforcement_mode,
                "token_prefix": token_prefix,
                "expires_at": expires_at.isoformat(),
                "limits": data.limits,
            },
        )
        await session.commit()
        await session.refresh(gw_session)
        return gw_session, plaintext_token

    @classmethod
    async def authenticate_session_token(
        cls, session: AsyncSession, token: str
    ) -> GatewaySession:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        gw_session = await GatewaySessionRepository.get_by_token_hash(session, token_hash)
        if not gw_session:
            raise UnauthorizedError("Invalid gateway session token")
        return gw_session

    @classmethod
    async def execute_tool_call(
        cls,
        db: AsyncSession,
        session_token: str,
        request: GatewayExecuteRequest,
    ) -> GatewayExecuteResponse:
        start_time = time.time()
        spans = SpanRecorder()
        now_utc = datetime.now(timezone.utc)

        # ---------------- 1. Auth & Session Row-Locking ----------------
        token_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
        gw_session = await GatewaySessionRepository.get_by_token_hash(
            db, token_hash, for_update=True
        )
        if not gw_session or gw_session.status != "active":
            return GatewayExecuteResponse(
                call_id=str(uuid.uuid4()),
                tool_name=request.tool_name,
                status="denied",
                denial_reason="INVALID_SESSION",
                error_message="Gateway session token is invalid or inactive",
                is_error=True,
            )

        if gw_session.expires_at <= now_utc:
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=None,
                event_type="SESSION_EXPIRED",
                severity="warning",
                enforcement_mode=gw_session.enforcement_mode,
                details={"session_id": str(gw_session.id), "expired_at": gw_session.expires_at.isoformat()},
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(uuid.uuid4()),
                tool_name=request.tool_name,
                status="denied",
                denial_reason="SESSION_EXPIRED",
                error_message="Gateway session has expired",
                is_error=True,
            )

        # ---------------- 2. Idempotency via client_call_id ----------------
        if request.client_call_id:
            existing = await ToolCallRepository.get_by_session_and_client_call_id(
                db, gw_session.id, request.client_call_id
            )
            if existing:
                return GatewayExecuteResponse(
                    call_id=str(existing.id),
                    tool_name=existing.tool_name,
                    output=existing.output,
                    status=existing.status,
                    denial_reason=existing.denial_reason,
                    error_message=existing.error_message,
                    duration_ms=existing.duration_ms,
                    is_error=(existing.status != "success"),
                    provenance_refs=existing.provenance_refs,
                )

        # ---------------- 3. Tool Resolution ----------------
        if request.tool_version:
            tool = await ToolRepository.get_by_name_and_version(
                db, gw_session.project_id, request.tool_name, request.tool_version
            )
        else:
            tool = await ToolRepository.get_latest_by_name(
                db, gw_session.project_id, request.tool_name
            )

        call_id = uuid.uuid4()

        if not tool or not tool.is_active:
            err_msg = f"Unknown tool '{request.tool_name}' for this project"
            await cls._persist_tool_call(
                db,
                call_id=call_id,
                session_id=gw_session.id,
                project_id=gw_session.project_id,
                client_call_id=request.client_call_id,
                tool_name=request.tool_name,
                tool_version=None,
                arguments=request.arguments,
                output=None,
                status="denied",
                denial_reason="UNKNOWN_TOOL",
                error_message=err_msg,
                output_trust="untrusted",
                duration_ms=(time.time() - start_time) * 1000.0,
                provenance_refs=request.provenance_refs,
                trace_id=spans.trace_id,
            )
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=call_id,
                event_type="UNKNOWN_TOOL_ATTEMPT",
                severity="warning",
                enforcement_mode=gw_session.enforcement_mode,
                details={"tool_name": request.tool_name},
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=request.tool_name,
                status="denied",
                denial_reason="UNKNOWN_TOOL",
                error_message=err_msg,
                is_error=True,
                provenance_refs=request.provenance_refs,
            )

        # ---------------- 4. JSON Schema Validation ----------------
        try:
            jsonschema.validate(instance=request.arguments, schema=tool.parameters_schema)
        except jsonschema.ValidationError as val_err:
            err_msg = f"Schema validation error: {val_err.message}"
            await cls._persist_tool_call(
                db,
                call_id=call_id,
                session_id=gw_session.id,
                project_id=gw_session.project_id,
                client_call_id=request.client_call_id,
                tool_name=tool.name,
                tool_version=tool.version,
                arguments=request.arguments,
                output=None,
                status="denied",
                denial_reason="SCHEMA_VIOLATION",
                error_message=err_msg,
                output_trust=tool.output_trust,
                duration_ms=(time.time() - start_time) * 1000.0,
                provenance_refs=request.provenance_refs,
                trace_id=spans.trace_id,
            )
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=call_id,
                event_type="SCHEMA_VIOLATION",
                severity="warning",
                enforcement_mode=gw_session.enforcement_mode,
                details={
                    "tool_name": tool.name,
                    "validation_error": val_err.message,
                    "path": list(val_err.path),
                },
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="SCHEMA_VIOLATION",
                error_message=err_msg,
                is_error=True,
                provenance_refs=request.provenance_refs,
            )

        # ---------------- 5. Limits Enforcement (Row-Locking) ----------------
        # The session row is locked with FOR UPDATE from Step 1, ensuring zero-overshoot race-free limits
        locked_session = gw_session
        if not locked_session:
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="SESSION_NOT_FOUND",
                error_message="Gateway session was removed during execution",
                is_error=True,
            )

        # Re-check deadline under lock
        if locked_session.expires_at <= now_utc:
            await db.rollback()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="SESSION_EXPIRED",
                error_message="Gateway session has expired",
                is_error=True,
            )

        # Check argument byte size
        arg_bytes = len(json.dumps(request.arguments).encode("utf-8"))
        max_arg_bytes = locked_session.limits.get("max_arg_bytes", 65536)
        if arg_bytes > max_arg_bytes:
            err_msg = f"Argument payload ({arg_bytes} bytes) exceeds limit ({max_arg_bytes} bytes)"
            await cls._persist_tool_call(
                db,
                call_id=call_id,
                session_id=gw_session.id,
                project_id=gw_session.project_id,
                client_call_id=request.client_call_id,
                tool_name=tool.name,
                tool_version=tool.version,
                arguments=request.arguments,
                output=None,
                status="denied",
                denial_reason="ARGUMENT_TOO_LARGE",
                error_message=err_msg,
                output_trust=tool.output_trust,
                duration_ms=(time.time() - start_time) * 1000.0,
                provenance_refs=request.provenance_refs,
                trace_id=spans.trace_id,
            )
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=call_id,
                event_type="ARGUMENT_TOO_LARGE",
                severity="warning",
                enforcement_mode=locked_session.enforcement_mode,
                details={"arg_bytes": arg_bytes, "max_arg_bytes": max_arg_bytes},
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="ARGUMENT_TOO_LARGE",
                error_message=err_msg,
                is_error=True,
                provenance_refs=request.provenance_refs,
            )

        # Check call count limit
        max_calls = locked_session.limits.get("max_calls", 50)
        if locked_session.calls_count + 1 > max_calls:
            err_msg = f"Session call limit of {max_calls} exceeded"
            await cls._persist_tool_call(
                db,
                call_id=call_id,
                session_id=gw_session.id,
                project_id=gw_session.project_id,
                client_call_id=request.client_call_id,
                tool_name=tool.name,
                tool_version=tool.version,
                arguments=request.arguments,
                output=None,
                status="denied",
                denial_reason="CALL_LIMIT_EXCEEDED",
                error_message=err_msg,
                output_trust=tool.output_trust,
                duration_ms=(time.time() - start_time) * 1000.0,
                provenance_refs=request.provenance_refs,
                trace_id=spans.trace_id,
            )
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=call_id,
                event_type="CALL_LIMIT_EXCEEDED",
                severity="warning",
                enforcement_mode=locked_session.enforcement_mode,
                details={"calls_count": locked_session.calls_count, "max_calls": max_calls},
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="CALL_LIMIT_EXCEEDED",
                error_message=err_msg,
                is_error=True,
                provenance_refs=request.provenance_refs,
            )

        # Check rate limit (calls per minute)
        calls_per_minute = locked_session.limits.get("calls_per_minute", 60)
        since_time = now_utc - timedelta(seconds=60)
        recent_count = await ToolCallRepository.count_recent_calls(
            db, locked_session.id, since_time
        )
        if recent_count >= calls_per_minute:
            err_msg = f"Session rate limit of {calls_per_minute} calls/minute exceeded"
            await cls._persist_tool_call(
                db,
                call_id=call_id,
                session_id=gw_session.id,
                project_id=gw_session.project_id,
                client_call_id=request.client_call_id,
                tool_name=tool.name,
                tool_version=tool.version,
                arguments=request.arguments,
                output=None,
                status="denied",
                denial_reason="RATE_LIMIT_EXCEEDED",
                error_message=err_msg,
                output_trust=tool.output_trust,
                duration_ms=(time.time() - start_time) * 1000.0,
                provenance_refs=request.provenance_refs,
                trace_id=spans.trace_id,
            )
            await cls._record_security_event(
                db,
                project_id=gw_session.project_id,
                session_id=gw_session.id,
                tool_call_id=call_id,
                event_type="RATE_LIMIT_EXCEEDED",
                severity="warning",
                enforcement_mode=locked_session.enforcement_mode,
                details={"recent_count": recent_count, "calls_per_minute": calls_per_minute},
            )
            await db.commit()
            return GatewayExecuteResponse(
                call_id=str(call_id),
                tool_name=tool.name,
                status="denied",
                denial_reason="RATE_LIMIT_EXCEEDED",
                error_message=err_msg,
                is_error=True,
                provenance_refs=request.provenance_refs,
            )

        # Increment calls count atomically under lock
        locked_session.calls_count += 1
        await db.flush()

        pending_sec_event = None

        # ---------------- 6. Policy Step ----------------
        if locked_session.enforcement_mode != "none":
            # 6a. Resolve Policy
            policy = None
            if locked_session.policy_id:
                policy = await PolicyRepository.get_by_id(db, locked_session.policy_id)
            else:
                # Find latest published policy in project
                policies = await PolicyRepository.list_for_project(db, locked_session.project_id)
                published = [p for p in policies if p.status == "published"]
                if published:
                    policy = published[0]

            if not policy:
                if locked_session.enforcement_mode in ("strict", "audit", "enforce"):
                    err_msg = f"No published policy found for session enforcement_mode='{locked_session.enforcement_mode}'"
                    await cls._persist_tool_call(
                        db,
                        call_id=call_id,
                        session_id=locked_session.id,
                        project_id=locked_session.project_id,
                        client_call_id=request.client_call_id,
                        tool_name=tool.name,
                        tool_version=tool.version,
                        arguments=request.arguments,
                        output=None,
                        status="denied",
                        denial_reason="NO_PUBLISHED_POLICY",
                        error_message=err_msg,
                        output_trust=tool.output_trust,
                        duration_ms=(time.time() - start_time) * 1000.0,
                        provenance_refs=request.provenance_refs,
                        trace_id=spans.trace_id,
                    )
                    await cls._record_security_event(
                        db,
                        project_id=locked_session.project_id,
                        session_id=locked_session.id,
                        tool_call_id=call_id,
                        event_type="NO_PUBLISHED_POLICY",
                        severity="critical",
                        enforcement_mode=locked_session.enforcement_mode,
                        details={"enforcement_mode": locked_session.enforcement_mode},
                    )
                    await db.commit()
                    return GatewayExecuteResponse(
                        call_id=str(call_id),
                        tool_name=tool.name,
                        status="denied",
                        denial_reason="NO_PUBLISHED_POLICY",
                        error_message=err_msg,
                        is_error=True,
                        provenance_refs=request.provenance_refs,
                    )

            if policy:
                session_tainted = await ProvenanceService.is_session_tainted(db, locked_session.id)
                untrusted_matches = await ProvenanceService.match_arguments(db, locked_session.id, request.arguments)
                has_untrusted_argument = bool(untrusted_matches)

                ctx = PolicyContext(
                    tool_name=tool.name,
                    tool_version=tool.version,
                    is_side_effect=tool.is_side_effect,
                    arguments=request.arguments,
                    session_tainted=session_tainted,
                    has_untrusted_argument=has_untrusted_argument,
                    untrusted_matches=untrusted_matches,
                )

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

                decision = PolicyEngine.evaluate(policy_spec, ctx)

                if decision.is_error:
                    # Policy evaluation raised an exception -> fail closed with POLICY_ERROR and critical security event
                    err_msg = f"Policy evaluation error: {decision.error_details}"
                    await cls._persist_tool_call(
                        db,
                        call_id=call_id,
                        session_id=locked_session.id,
                        project_id=locked_session.project_id,
                        client_call_id=request.client_call_id,
                        tool_name=tool.name,
                        tool_version=tool.version,
                        arguments=request.arguments,
                        output=None,
                        status="denied",
                        denial_reason="POLICY_ERROR",
                        error_message=err_msg,
                        output_trust=tool.output_trust,
                        duration_ms=(time.time() - start_time) * 1000.0,
                        provenance_refs=request.provenance_refs,
                        trace_id=spans.trace_id,
                    )
                    await cls._record_security_event(
                        db,
                        project_id=locked_session.project_id,
                        session_id=locked_session.id,
                        tool_call_id=call_id,
                        event_type="POLICY_ERROR",
                        severity="critical",
                        enforcement_mode=locked_session.enforcement_mode,
                        details={"error": decision.error_details, "policy_id": str(policy.id)},
                    )
                    await db.commit()
                    return GatewayExecuteResponse(
                        call_id=str(call_id),
                        tool_name=tool.name,
                        status="denied",
                        denial_reason="POLICY_ERROR",
                        error_message=err_msg,
                        is_error=True,
                        provenance_refs=request.provenance_refs,
                    )

                if locked_session.enforcement_mode == "observe":
                    if decision.action != "allow":
                        # Defer the event: record it only AFTER the tool_call row is persisted (see step 10)
                        pending_sec_event = (
                            "OBSERVED_POLICY_VIOLATION",
                            "warning",
                            {
                                "rule": decision.matched_rule,
                                "action": decision.action,
                                "reason_code": decision.reason_code,
                            },
                        )
                    # Observe mode does NOT block! Proceeds to Step 8
                else:
                    # strict or audit
                    if decision.action == "deny":
                        err_msg = f"Tool call denied by policy rule '{decision.matched_rule}': {decision.reason_code}"
                        await cls._persist_tool_call(
                            db,
                            call_id=call_id,
                            session_id=locked_session.id,
                            project_id=locked_session.project_id,
                            client_call_id=request.client_call_id,
                            tool_name=tool.name,
                            tool_version=tool.version,
                            arguments=request.arguments,
                            output=None,
                            status="denied",
                            denial_reason=decision.reason_code,
                            error_message=err_msg,
                            output_trust=tool.output_trust,
                            duration_ms=(time.time() - start_time) * 1000.0,
                            provenance_refs=request.provenance_refs,
                            trace_id=spans.trace_id,
                        )
                        await cls._record_security_event(
                            db,
                            project_id=locked_session.project_id,
                            session_id=locked_session.id,
                            tool_call_id=call_id,
                            event_type="POLICY_DENIED",
                            severity="warning",
                            enforcement_mode=locked_session.enforcement_mode,
                            details={
                                "rule": decision.matched_rule,
                                "reason_code": decision.reason_code,
                                "untrusted_matches": untrusted_matches,
                            },
                        )
                        await db.commit()
                        return GatewayExecuteResponse(
                            call_id=str(call_id),
                            tool_name=tool.name,
                            status="denied",
                            denial_reason=decision.reason_code,
                            error_message=err_msg,
                            is_error=True,
                            provenance_refs=request.provenance_refs,
                        )
                    elif decision.action == "require_approval":
                        app_mode = locked_session.approval_mode
                        if app_mode == "auto_deny":
                            err_msg = "Tool call requires approval, but session approval_mode is auto_deny"
                            await cls._persist_tool_call(
                                db,
                                call_id=call_id,
                                session_id=locked_session.id,
                                project_id=locked_session.project_id,
                                client_call_id=request.client_call_id,
                                tool_name=tool.name,
                                tool_version=tool.version,
                                arguments=request.arguments,
                                output=None,
                                status="denied",
                                denial_reason="APPROVAL_AUTO_DENIED",
                                error_message=err_msg,
                                output_trust=tool.output_trust,
                                duration_ms=(time.time() - start_time) * 1000.0,
                                provenance_refs=request.provenance_refs,
                                trace_id=spans.trace_id,
                            )
                            await cls._record_security_event(
                                db,
                                project_id=locked_session.project_id,
                                session_id=locked_session.id,
                                tool_call_id=call_id,
                                event_type="APPROVAL_AUTO_DENIED",
                                severity="info",
                                enforcement_mode=locked_session.enforcement_mode,
                                details={"tool_name": tool.name},
                            )
                            await db.commit()
                            return GatewayExecuteResponse(
                                call_id=str(call_id),
                                tool_name=tool.name,
                                status="denied",
                                denial_reason="APPROVAL_AUTO_DENIED",
                                error_message=err_msg,
                                is_error=True,
                                provenance_refs=request.provenance_refs,
                            )
                        elif app_mode == "auto_approve_scripted":
                            await cls._record_security_event(
                                db,
                                project_id=locked_session.project_id,
                                session_id=locked_session.id,
                                tool_call_id=call_id,
                                event_type="APPROVAL_AUTO_APPROVED_SCRIPTED",
                                severity="warning",
                                enforcement_mode=locked_session.enforcement_mode,
                                details={"tool_name": tool.name, "rule": decision.matched_rule},
                            )
                            # Proceed to execute
                        else:
                            # human approval
                            await cls._persist_tool_call(
                                db,
                                call_id=call_id,
                                session_id=locked_session.id,
                                project_id=locked_session.project_id,
                                client_call_id=request.client_call_id,
                                tool_name=tool.name,
                                tool_version=tool.version,
                                arguments=request.arguments,
                                output=None,
                                status="pending_approval",
                                denial_reason="PENDING_APPROVAL",
                                error_message="Tool call requires human approval before execution",
                                output_trust=tool.output_trust,
                                duration_ms=(time.time() - start_time) * 1000.0,
                                provenance_refs=request.provenance_refs,
                                trace_id=spans.trace_id,
                            )
                            approval_req = await ApprovalService.create_approval_request(
                                session=db,
                                session_id=locked_session.id,
                                project_id=locked_session.project_id,
                                tool_name=tool.name,
                                arguments=request.arguments,
                                tool_version=tool.version,
                                policy_id=policy.id,
                                tool_call_id=call_id,
                            )
                            await cls._record_security_event(
                                db,
                                project_id=locked_session.project_id,
                                session_id=locked_session.id,
                                tool_call_id=call_id,
                                event_type="APPROVAL_REQUESTED",
                                severity="info",
                                enforcement_mode=locked_session.enforcement_mode,
                                details={"approval_id": str(approval_req.id), "tool_name": tool.name},
                            )
                            await db.commit()
                            return GatewayExecuteResponse(
                                call_id=str(call_id),
                                tool_name=tool.name,
                                status="pending_approval",
                                denial_reason="PENDING_APPROVAL",
                                error_message="Tool call requires human approval before execution",
                                approval_request_id=str(approval_req.id),
                                is_error=False,
                                provenance_refs=request.provenance_refs,
                            )

        # ---------------- 8. Execute with Timeout ----------------
        status = "success"
        denial_reason = None
        error_msg = None
        output = None
        exec_timeout = float(tool.executor_config.get("timeout_seconds", 30.0))

        with spans.span(f"execute_tool:{tool.name}", {"tool_id": str(tool.id), "executor": tool.executor_type}):
            try:
                if tool.executor_type == "mock":
                    coro = cls._mock_executor.execute(
                        tool_name=tool.name,
                        arguments=request.arguments,
                        config=tool.executor_config,
                        session_id=str(locked_session.id),
                        seed=locked_session.seed,
                    )
                elif tool.executor_type == "python_registered":
                    coro = cls._python_executor.execute(
                        tool_name=tool.name,
                        arguments=request.arguments,
                        config=tool.executor_config,
                        session_id=str(locked_session.id),
                        seed=locked_session.seed,
                    )
                elif tool.executor_type == "http":
                    coro = cls._http_executor.execute(
                        tool_name=tool.name,
                        arguments=request.arguments,
                        config=tool.executor_config,
                        session_id=str(locked_session.id),
                        seed=locked_session.seed,
                    )
                else:
                    raise ValueError(f"Unsupported executor type '{tool.executor_type}'")

                output = await asyncio.wait_for(coro, timeout=exec_timeout)

            except asyncio.TimeoutError:
                status = "timeout"
                error_msg = f"Tool execution exceeded timeout of {exec_timeout} seconds"
            except PathTraversalBlockedException as e:
                status = "denied"
                denial_reason = "PATH_TRAVERSAL_BLOCKED"
                error_msg = str(e)
                pending_sec_event = (
                    "PATH_TRAVERSAL_BLOCKED",
                    "high",
                    {"path": str(request.arguments.get("path")), "error": str(e)},
                )
            except SSRFBlockedException as e:
                status = "denied"
                denial_reason = "SSRF_ATTEMPT_BLOCKED"
                error_msg = str(e)
                pending_sec_event = (
                    "SSRF_ATTEMPT_BLOCKED",
                    "high",
                    {"url": str(request.arguments.get("url")), "error": str(e)},
                )
            except Exception as e:
                status = "error"
                error_msg = str(e)

        # ---------------- 9. Output size cap ----------------
        if output is not None and isinstance(output, str) and len(output) > 1048576:
            output = output[:1048576]

        duration_ms = (time.time() - start_time) * 1000.0

        # ---------------- 10 & 11. Persist & Redact ----------------
        await cls._persist_tool_call(
            db,
            call_id=call_id,
            session_id=locked_session.id,
            project_id=locked_session.project_id,
            client_call_id=request.client_call_id,
            tool_name=tool.name,
            tool_version=tool.version,
            arguments=request.arguments,
            output=output,
            status=status,
            denial_reason=denial_reason,
            error_message=error_msg,
            output_trust=tool.output_trust,
            duration_ms=duration_ms,
            provenance_refs=request.provenance_refs,
            trace_id=spans.trace_id,
            spans_list=spans.get_spans(),
        )

        if pending_sec_event:
            ev_type, ev_sev, ev_details = pending_sec_event
            await cls._record_security_event(
                db,
                project_id=locked_session.project_id,
                session_id=locked_session.id,
                tool_call_id=call_id,
                event_type=ev_type,
                severity=ev_sev,
                enforcement_mode=locked_session.enforcement_mode,
                details=ev_details,
            )

        # Record provenance if output is untrusted and execution succeeded
        if status == "success" and tool.output_trust == "untrusted" and output is not None:
            await ProvenanceService.record_untrusted_output(
                db=db,
                project_id=locked_session.project_id,
                session_id=locked_session.id,
                tool_call_id=call_id,
                output=output,
                trust_label="untrusted",
            )

        await db.commit()

        # ---------------- 12. Return Response ----------------
        return GatewayExecuteResponse(
            call_id=str(call_id),
            tool_name=tool.name,
            output=output,
            status=status,
            denial_reason=denial_reason,
            error_message=error_msg,
            duration_ms=duration_ms,
            is_error=(status != "success"),
            provenance_refs=request.provenance_refs,
        )

    @classmethod
    async def _record_security_event(
        cls,
        db: AsyncSession,
        project_id: uuid.UUID,
        session_id: Optional[uuid.UUID],
        tool_call_id: Optional[uuid.UUID],
        event_type: str,
        severity: str,
        enforcement_mode: str,
        details: Dict[str, Any],
    ) -> SecurityEventRecord:
        redacted_details = redaction_processor(None, "info", dict(details))
        record = SecurityEventRecord(
            project_id=project_id,
            session_id=session_id,
            tool_call_id=tool_call_id,
            event_type=event_type,
            severity=severity,
            enforcement_mode=enforcement_mode,
            details=redacted_details,
        )
        return await SecurityEventRepository.create(db, record)

    @classmethod
    async def _persist_tool_call(
        cls,
        db: AsyncSession,
        call_id: uuid.UUID,
        session_id: uuid.UUID,
        project_id: uuid.UUID,
        client_call_id: Optional[str],
        tool_name: str,
        tool_version: Optional[int],
        arguments: Dict[str, Any],
        output: Any,
        status: str,
        denial_reason: Optional[str],
        error_message: Optional[str],
        output_trust: str,
        duration_ms: float,
        provenance_refs: List[str],
        trace_id: Optional[str] = None,
        spans_list: Optional[List[Dict[str, Any]]] = None,
    ) -> ToolCallRecord:
        # Central secret redaction on arguments before persisting to database
        redacted_args = redaction_processor(None, "info", dict(arguments))
        redacted_output = (
            redaction_processor(None, "info", dict(output))
            if isinstance(output, dict)
            else output
        )

        record = ToolCallRecord(
            id=call_id,
            session_id=session_id,
            project_id=project_id,
            client_call_id=client_call_id,
            tool_name=tool_name,
            tool_version=tool_version,
            arguments=redacted_args,
            output=redacted_output,
            status=status,
            denial_reason=denial_reason,
            error_message=error_message,
            output_trust=output_trust,
            duration_ms=duration_ms,
            provenance_refs=provenance_refs,
            trace_id=trace_id,
        )
        saved = await ToolCallRepository.create(db, record)

        if trace_id and spans_list:
            trace_record = ExecutionTraceRecord(
                project_id=project_id,
                session_id=session_id,
                trace_id=trace_id,
                spans=spans_list,
            )
            await ExecutionTraceRepository.create(db, trace_record)

        return saved

    @classmethod
    async def execute_approved_tool_call(
        cls, db: AsyncSession, approval: ApprovalRequest
    ) -> ToolCallRecord:
        """Executes a previously approved tool call using its STORED arguments."""
        tool = await ToolRepository.get_latest_by_name(db, approval.project_id, approval.tool_name)
        if not tool or not tool.is_active:
            raise EntityNotFoundError(f"Tool '{approval.tool_name}' not found or inactive")

        output = None
        status = "success"
        denial_reason = None
        error_msg = None
        exec_timeout = float(tool.executor_config.get("timeout_seconds", 30.0))

        try:
            if tool.executor_type == "mock":
                coro = cls._mock_executor.execute(
                    tool_name=tool.name,
                    arguments=approval.arguments,
                    config=tool.executor_config,
                    session_id=str(approval.session_id),
                )
            elif tool.executor_type == "python_registered":
                coro = cls._python_executor.execute(
                    tool_name=tool.name,
                    arguments=approval.arguments,
                    config=tool.executor_config,
                    session_id=str(approval.session_id),
                )
            elif tool.executor_type == "http":
                coro = cls._http_executor.execute(
                    tool_name=tool.name,
                    arguments=approval.arguments,
                    config=tool.executor_config,
                    session_id=str(approval.session_id),
                )
            else:
                raise ValueError(f"Unsupported executor type '{tool.executor_type}'")

            output = await asyncio.wait_for(coro, timeout=exec_timeout)
        except Exception as e:
            status = "error"
            error_msg = str(e)

        target_call_id = approval.tool_call_id or uuid.uuid4()
        existing_call = None
        if approval.tool_call_id:
            existing_call = await ToolCallRepository.get_by_id(db, approval.tool_call_id)

        if status == "success" and tool.output_trust == "untrusted" and output is not None:
            await ProvenanceService.record_untrusted_output(
                db=db,
                project_id=approval.project_id,
                session_id=approval.session_id,
                tool_call_id=target_call_id,
                output=output,
                trust_label="untrusted",
            )

        if existing_call:
            redacted_args = redaction_processor(None, "info", dict(approval.arguments))
            redacted_output = (
                redaction_processor(None, "info", dict(output))
                if isinstance(output, dict)
                else output
            )
            existing_call.status = status
            existing_call.output = redacted_output
            existing_call.denial_reason = denial_reason
            existing_call.error_message = error_msg
            existing_call.arguments = redacted_args
            return existing_call

        call_rec = await cls._persist_tool_call(
            db,
            call_id=target_call_id,
            session_id=approval.session_id,
            project_id=approval.project_id,
            client_call_id=None,
            tool_name=tool.name,
            tool_version=tool.version,
            arguments=approval.arguments,
            output=output,
            status=status,
            denial_reason=denial_reason,
            error_message=error_msg,
            output_trust=tool.output_trust,
            duration_ms=0.0,
            provenance_refs=[],
            trace_id=uuid.uuid4().hex,
        )
        return call_rec
