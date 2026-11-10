from datetime import datetime
from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError
from backend.app.core.pagination import PaginatedResponse
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import (
    get_api_key_auth,
    get_project_context,
    require_project_member,
)
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember
from backend.app.modules.projects.repository import (
    ApiKeyRepository,
    MemberRepository,
    ProjectRepository,
)
from backend.app.modules.projects.schemas import (
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyResponse,
    ProjectCreateRequest,
    ProjectMemberCreateRequest,
    ProjectMemberResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from backend.app.modules.projects.service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    data: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    project = await ProjectService.create_project(
        session=session, data=data, user=current_user
    )
    return ProjectResponse.model_validate(project)


@router.get("", response_model=PaginatedResponse[ProjectResponse])
async def list_projects(
    limit: int = Query(50, ge=1, le=100),
    cursor: Optional[datetime] = Query(None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ProjectResponse]:
    items, has_more = await ProjectRepository.list_for_user(
        session=session,
        user_id=current_user.id,
        is_admin=current_user.is_admin,
        limit=limit,
        cursor=cursor,
    )
    next_cursor = items[-1].created_at.isoformat() if has_more and items else None
    return PaginatedResponse(
        items=[ProjectResponse.model_validate(p) for p in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
) -> ProjectResponse:
    project, _ = context
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    data: ProjectUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    project, _ = context
    updated = await ProjectService.update_project(
        session=session, project=project, data=data, user=current_user
    )
    return ProjectResponse.model_validate(updated)


@router.delete("/{project_id}")
async def delete_project(
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    await ProjectService.delete_project(
        session=session, project=project, user=current_user
    )
    return {"detail": "Project deleted successfully"}


# ---------------- Member Management ----------------


@router.get("/{project_id}/members", response_model=List[ProjectMemberResponse])
async def list_members(
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ProjectMemberResponse]:
    project, _ = context
    members = await MemberRepository.list_members(session, project.id)
    out = []
    for m in members:
        out.append(
            ProjectMemberResponse(
                id=m.id,
                project_id=m.project_id,
                user_id=m.user_id,
                email=m.user.email if m.user else None,
                full_name=m.user.full_name if m.user else None,
                role=m.role,
                can_approve=m.can_approve,
                created_at=m.created_at,
            )
        )
    return out


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    data: ProjectMemberCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ProjectMemberResponse:
    project, _ = context
    member = await ProjectService.add_member(
        session=session, project=project, data=data, actor=current_user
    )
    # Reload with user relation
    loaded = await MemberRepository.get_member(session, project.id, member.user_id)
    return ProjectMemberResponse(
        id=member.id,
        project_id=member.project_id,
        user_id=member.user_id,
        email=loaded.user.email if loaded and loaded.user else None,
        full_name=loaded.user.full_name if loaded and loaded.user else None,
        role=member.role,
        can_approve=member.can_approve,
        created_at=member.created_at,
    )


@router.delete("/{project_id}/members/{user_id}")
async def remove_member(
    user_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    await ProjectService.remove_member(
        session=session, project=project, target_user_id=user_id, actor=current_user
    )
    return {"detail": "Member removed successfully"}


# ---------------- API Keys ----------------


@router.post(
    "/{project_id}/api-keys",
    response_model=ApiKeyCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_api_key(
    data: ApiKeyCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ApiKeyCreatedResponse:
    project, _ = context
    return await ProjectService.create_api_key(
        session=session, project=project, data=data, actor=current_user
    )


@router.get("/{project_id}/api-keys", response_model=List[ApiKeyResponse])
async def list_api_keys(
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ApiKeyResponse]:
    project, _ = context
    keys = await ApiKeyRepository.list_keys(session, project.id)
    return [ApiKeyResponse.model_validate(k) for k in keys]


@router.delete("/{project_id}/api-keys/{key_id}")
async def revoke_api_key(
    key_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    await ProjectService.revoke_api_key(
        session=session, project=project, key_id=key_id, actor=current_user
    )
    return {"detail": "API key revoked successfully"}


# Project verification endpoint using API Key auth
@router.get("/{project_id}/verify-key")
async def verify_api_key_access(
    project_id: uuid.UUID,
    api_key: ApiKey = Depends(get_api_key_auth),
) -> dict:
    if api_key.project_id != project_id:
        raise EntityNotFoundError("Project not found")
    return {
        "status": "valid",
        "project_id": str(project_id),
        "key_name": api_key.name,
        "key_prefix": api_key.key_prefix,
        "scopes": api_key.scopes,
    }
