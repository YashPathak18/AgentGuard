from typing import Callable, List, Optional, Tuple
import uuid
from fastapi import Depends, Header, Path
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import (
    EntityNotFoundError,
    ForbiddenError,
    UnauthorizedError,
)
from backend.app.core.security import hash_api_key
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember
from backend.app.modules.projects.repository import (
    ApiKeyRepository,
    MemberRepository,
    ProjectRepository,
)


async def get_project_context(
    project_id: uuid.UUID = Path(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Tuple[Project, Optional[ProjectMember]]:
    project = await ProjectRepository.get_by_id(session, project_id)
    if not project:
        raise EntityNotFoundError("Project not found")

    member = await MemberRepository.get_member(session, project_id, current_user.id)

    # Foreign-tenant access returns 404 (unless platform admin)
    if not member and not current_user.is_admin:
        raise EntityNotFoundError("Project not found")

    return project, member


def require_project_member(
    allowed_roles: Optional[List[str]] = None,
) -> Callable:
    async def dependency(
        context: Tuple[Project, Optional[ProjectMember]] = Depends(get_project_context),
        current_user: User = Depends(get_current_user),
    ) -> Tuple[Project, Optional[ProjectMember]]:
        project, member = context
        if current_user.is_admin:
            return project, member

        if not member:
            raise EntityNotFoundError("Project not found")

        if allowed_roles and member.role not in allowed_roles:
            raise ForbiddenError(
                f"Role '{member.role}' has insufficient permissions for this operation"
            )

        return project, member

    return dependency


async def get_api_key_auth(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
    session: AsyncSession = Depends(get_db),
) -> ApiKey:
    raw_key = x_api_key
    if not raw_key and authorization:
        parts = authorization.split()
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].startswith("ag_live_"):
            raw_key = parts[1]

    if not raw_key:
        raise UnauthorizedError("Missing API key")

    hashed = hash_api_key(raw_key)
    api_key = await ApiKeyRepository.get_by_hashed_key(session, hashed)
    if not api_key or not api_key.is_active:
        raise UnauthorizedError("Invalid or revoked API key")

    await ApiKeyRepository.update_last_used(session, api_key.id)
    await session.commit()
    return api_key
