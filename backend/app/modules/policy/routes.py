from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError, PermissionDeniedError
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.policy.models import Policy
from backend.app.modules.policy.repository import PolicyRepository
from backend.app.modules.policy.schemas import (
    PolicyCreateRequest,
    PolicyResponse,
    PolicySimulateRequest,
    PolicySimulateResponse,
    PolicyUpdateRequest,
)
from backend.app.modules.policy.service import PolicyService
from backend.app.modules.projects.models import Project, ProjectMember

router = APIRouter(tags=["Policies"])


@router.post(
    "/projects/{project_id}/policies",
    response_model=PolicyResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_policy(
    project_id: uuid.UUID,
    data: PolicyCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PolicyResponse:
    project, _ = context
    policy = await PolicyService.create_policy(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    return PolicyResponse.model_validate(policy)


@router.get(
    "/projects/{project_id}/policies",
    response_model=List[PolicyResponse],
)
async def list_policies(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[PolicyResponse]:
    project, _ = context
    policies = await PolicyRepository.list_for_project(session, project.id)
    return [PolicyResponse.model_validate(p) for p in policies]


@router.get(
    "/projects/{project_id}/policies/{policy_id}",
    response_model=PolicyResponse,
)
async def get_policy(
    project_id: uuid.UUID,
    policy_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> PolicyResponse:
    project, _ = context
    policy = await PolicyRepository.get_by_id(session, policy_id)
    if not policy or policy.project_id != project.id:
        raise EntityNotFoundError("Policy not found")
    return PolicyResponse.model_validate(policy)


@router.patch(
    "/projects/{project_id}/policies/{policy_id}",
    response_model=PolicyResponse,
)
async def update_policy(
    project_id: uuid.UUID,
    policy_id: uuid.UUID,
    data: PolicyUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PolicyResponse:
    project, _ = context
    policy = await PolicyRepository.get_by_id(session, policy_id)
    if not policy or policy.project_id != project.id:
        raise EntityNotFoundError("Policy not found")

    updated = await PolicyService.update_policy(
        session=session,
        policy_id=policy.id,
        data=data,
        actor=current_user,
    )
    return PolicyResponse.model_validate(updated)


@router.post(
    "/projects/{project_id}/policies/{policy_id}/publish",
    response_model=PolicyResponse,
)
async def publish_policy(
    project_id: uuid.UUID,
    policy_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PolicyResponse:
    project, member = context
    is_owner_or_admin = current_user.is_admin or (member is not None and member.role in ("owner", "admin"))
    if not is_owner_or_admin:
        raise PermissionDeniedError("Only project owners or administrators can publish policies")

    policy = await PolicyRepository.get_by_id(session, policy_id)
    if not policy or policy.project_id != project.id:
        raise EntityNotFoundError("Policy not found")

    published = await PolicyService.publish_policy(
        session=session,
        policy_id=policy.id,
        actor=current_user,
        is_owner_or_admin=True,
    )
    return PolicyResponse.model_validate(published)


@router.post(
    "/projects/{project_id}/policies/{policy_id}/simulate",
    response_model=PolicySimulateResponse,
)
async def simulate_policy(
    project_id: uuid.UUID,
    policy_id: uuid.UUID,
    data: PolicySimulateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> PolicySimulateResponse:
    project, _ = context
    policy = await PolicyRepository.get_by_id(session, policy_id)
    if not policy or policy.project_id != project.id:
        raise EntityNotFoundError("Policy not found")

    return await PolicyService.simulate_policy(
        session=session,
        policy_id=policy.id,
        req=data,
    )
