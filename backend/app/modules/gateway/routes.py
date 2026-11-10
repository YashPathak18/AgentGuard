from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError, UnauthorizedError
from backend.app.modules.gateway.models import GatewaySession
from backend.app.modules.gateway.repository import (
    GatewaySessionRepository,
    SecurityEventRepository,
    ToolCallRepository,
)
from backend.app.modules.gateway.schemas import (
    GatewayExecuteRequest,
    GatewayExecuteResponse,
    GatewaySessionCreateRequest,
    GatewaySessionResponse,
    SecurityEventResponse,
    ToolCallRecordResponse,
)
from backend.app.modules.gateway.service import GatewayService
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.projects.models import Project, ProjectMember

router = APIRouter(tags=["gateway"])


# ---------------- Project Session Management ----------------


@router.post(
    "/projects/{project_id}/gateway/sessions",
    response_model=GatewaySessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    project_id: uuid.UUID,
    data: GatewaySessionCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> GatewaySessionResponse:
    project, _ = context
    gw_session, plaintext_token = await GatewayService.create_session(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    resp = GatewaySessionResponse.model_validate(gw_session)
    resp.session_token = plaintext_token
    return resp


@router.get(
    "/projects/{project_id}/gateway/sessions/{session_id}",
    response_model=GatewaySessionResponse,
)
async def get_session(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> GatewaySessionResponse:
    project, _ = context
    gw_session = await GatewaySessionRepository.get_by_id(session, session_id)
    if not gw_session or gw_session.project_id != project.id:
        raise EntityNotFoundError("Gateway session not found")
    return GatewaySessionResponse.model_validate(gw_session)


@router.get(
    "/projects/{project_id}/gateway/sessions/{session_id}/calls",
    response_model=List[ToolCallRecordResponse],
)
async def list_session_calls(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ToolCallRecordResponse]:
    project, _ = context
    gw_session = await GatewaySessionRepository.get_by_id(session, session_id)
    if not gw_session or gw_session.project_id != project.id:
        raise EntityNotFoundError("Gateway session not found")

    calls = await ToolCallRepository.list_for_session(session, session_id)
    return [ToolCallRecordResponse.model_validate(c) for c in calls]


@router.get(
    "/projects/{project_id}/gateway/sessions/{session_id}/security-events",
    response_model=List[SecurityEventResponse],
)
async def list_session_security_events(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[SecurityEventResponse]:
    project, _ = context
    gw_session = await GatewaySessionRepository.get_by_id(session, session_id)
    if not gw_session or gw_session.project_id != project.id:
        raise EntityNotFoundError("Gateway session not found")

    events = await SecurityEventRepository.list_for_session(session, session_id)
    return [SecurityEventResponse.model_validate(e) for e in events]


# ---------------- Gateway Data Plane Execution ----------------


@router.post(
    "/gateway/execute",
    response_model=GatewayExecuteResponse,
)
async def execute_tool(
    request: GatewayExecuteRequest,
    authorization: Optional[str] = Header(None),
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token"),
    session: AsyncSession = Depends(get_db),
) -> GatewayExecuteResponse:
    # Resolve token from Authorization: Bearer <token> or X-Session-Token header
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif x_session_token:
        token = x_session_token.strip()

    if not token:
        raise UnauthorizedError("Missing gateway session bearer token")

    res = await GatewayService.execute_tool_call(
        db=session,
        session_token=token,
        request=request,
    )
    return res


@router.get(
    "/gateway/calls/{call_id}",
    response_model=GatewayExecuteResponse,
)
async def get_tool_call(
    call_id: uuid.UUID,
    authorization: Optional[str] = Header(None),
    x_session_token: Optional[str] = Header(None, alias="X-Session-Token"),
    session: AsyncSession = Depends(get_db),
) -> GatewayExecuteResponse:
    # Resolve token
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif x_session_token:
        token = x_session_token.strip()

    if not token:
        raise UnauthorizedError("Missing gateway session bearer token")

    gw_session = await GatewayService.authenticate_session_token(session, token)
    call_rec = await ToolCallRepository.get_by_id(session, call_id)
    if not call_rec or call_rec.session_id != gw_session.id:
        raise EntityNotFoundError("Tool call not found")

    return GatewayExecuteResponse(
        call_id=str(call_rec.id),
        tool_name=call_rec.tool_name,
        output=call_rec.output,
        status=call_rec.status,
        denial_reason=call_rec.denial_reason,
        error_message=call_rec.error_message,
        duration_ms=call_rec.duration_ms,
        is_error=(call_rec.status not in ("success", "pending_approval")),
        provenance_refs=call_rec.provenance_refs,
    )
