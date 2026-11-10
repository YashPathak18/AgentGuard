from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.approvals.models import ApprovalRequest
from backend.app.modules.gateway.models import GatewaySession, SecurityEventRecord, ToolCallRecord
from backend.app.modules.gateway.repository import GatewaySessionRepository, SecurityEventRepository
from backend.app.modules.gateway.schemas import GatewaySessionResponse, SecurityEventResponse
from backend.app.modules.projects.models import Project, ProjectMember
from backend.app.modules.security.schemas import SecuritySummaryResponse

router = APIRouter(tags=["Security"])


@router.get(
    "/projects/{project_id}/security/summary",
    response_model=SecuritySummaryResponse,
)
async def get_security_summary(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> SecuritySummaryResponse:
    project, _ = context

    # 1. Total tool calls
    stmt_calls = select(func.count(ToolCallRecord.id)).where(ToolCallRecord.project_id == project.id)
    total_calls = (await session.execute(stmt_calls)).scalar_one() or 0

    # 2. Denied calls
    stmt_denied = select(func.count(ToolCallRecord.id)).where(
        ToolCallRecord.project_id == project.id, ToolCallRecord.status == "denied"
    )
    denied_calls = (await session.execute(stmt_denied)).scalar_one() or 0

    # 3. Security events count
    stmt_events = select(func.count(SecurityEventRecord.id)).where(
        SecurityEventRecord.project_id == project.id
    )
    events_count = (await session.execute(stmt_events)).scalar_one() or 0

    # 4. Pending approvals
    stmt_pending = select(func.count(ApprovalRequest.id)).where(
        ApprovalRequest.project_id == project.id, ApprovalRequest.status == "pending"
    )
    pending_approvals = (await session.execute(stmt_pending)).scalar_one() or 0

    # 5. Tainted sessions
    stmt_tainted = select(func.count(GatewaySession.id)).where(
        GatewaySession.project_id == project.id, GatewaySession.is_tainted.is_(True)
    )
    tainted_sessions = (await session.execute(stmt_tainted)).scalar_one() or 0

    # 6. Active sessions
    stmt_active = select(func.count(GatewaySession.id)).where(
        GatewaySession.project_id == project.id, GatewaySession.status == "active"
    )
    active_sessions = (await session.execute(stmt_active)).scalar_one() or 0

    return SecuritySummaryResponse(
        total_tool_calls=total_calls,
        denied_calls=denied_calls,
        security_events_count=events_count,
        pending_approvals=pending_approvals,
        tainted_sessions_count=tainted_sessions,
        active_sessions_count=active_sessions,
    )


@router.get(
    "/projects/{project_id}/security/events",
    response_model=List[SecurityEventResponse],
)
async def list_security_events(
    project_id: uuid.UUID,
    event_type: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[SecurityEventResponse]:
    project, _ = context
    events = await SecurityEventRepository.list_for_project(
        session, project.id, event_type=event_type, severity=severity, limit=limit
    )
    return [SecurityEventResponse.model_validate(e) for e in events]


@router.get(
    "/projects/{project_id}/security/sessions",
    response_model=List[GatewaySessionResponse],
)
async def list_security_sessions(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[GatewaySessionResponse]:
    project, _ = context
    sessions = await GatewaySessionRepository.list_for_project(session, project.id)
    return [GatewaySessionResponse.model_validate(s) for s in sessions]
