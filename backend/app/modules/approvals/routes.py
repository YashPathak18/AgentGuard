from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.approvals.models import ApprovalRequest
from backend.app.modules.approvals.repository import ApprovalRepository
from backend.app.modules.approvals.schemas import ApprovalDecisionRequest, ApprovalRequestResponse
from backend.app.modules.approvals.service import ApprovalService
from backend.app.modules.identity.models import User
from backend.app.modules.projects.models import Project, ProjectMember

router = APIRouter(tags=["Approvals"])


@router.get(
    "/projects/{project_id}/approvals",
    response_model=List[ApprovalRequestResponse],
)
async def list_approvals(
    project_id: uuid.UUID,
    status: Optional[str] = Query(None),
    session_id: Optional[uuid.UUID] = Query(None),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ApprovalRequestResponse]:
    project, _ = context
    approvals = await ApprovalRepository.list_for_project(
        session, project.id, status=status, session_id=session_id
    )
    return [ApprovalRequestResponse.model_validate(a) for a in approvals]


@router.get(
    "/projects/{project_id}/approvals/{approval_id}",
    response_model=ApprovalRequestResponse,
)
async def get_approval(
    project_id: uuid.UUID,
    approval_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> ApprovalRequestResponse:
    project, _ = context
    approval = await ApprovalRepository.get_by_id(session, approval_id)
    if not approval or approval.project_id != project.id:
        raise EntityNotFoundError("Approval request not found")
    return ApprovalRequestResponse.model_validate(approval)


@router.post(
    "/projects/{project_id}/approvals/{approval_id}/decision",
    response_model=ApprovalRequestResponse,
)
async def decide_approval(
    project_id: uuid.UUID,
    approval_id: uuid.UUID,
    data: ApprovalDecisionRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApprovalRequestResponse:
    project, member = context
    approval = await ApprovalService.decide_approval(
        session=session,
        project_id=project.id,
        approval_id=approval_id,
        data=data,
        actor=current_user,
        member=member,
    )
    return ApprovalRequestResponse.model_validate(approval)
