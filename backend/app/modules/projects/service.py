import re
from typing import List, Optional, Tuple
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import (
    ConflictError,
    EntityNotFoundError,
    ForbiddenError,
)
from backend.app.core.security import generate_api_key
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.identity.repository import UserRepository
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember
from backend.app.modules.projects.repository import (
    ApiKeyRepository,
    MemberRepository,
    ProjectRepository,
)
from backend.app.modules.projects.schemas import (
    ApiKeyCreateRequest,
    ApiKeyCreatedResponse,
    ProjectCreateRequest,
    ProjectMemberCreateRequest,
    ProjectUpdateRequest,
)


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-")


class ProjectService:
    @staticmethod
    async def create_project(
        session: AsyncSession, data: ProjectCreateRequest, user: User
    ) -> Project:
        slug = data.slug or slugify(data.name)
        if not slug:
            slug = f"project-{uuid.uuid4().hex[:8]}"

        existing = await ProjectRepository.get_by_slug(session, slug)
        if existing:
            raise ConflictError(f"A project with slug '{slug}' already exists")

        project = await ProjectRepository.create(
            session=session,
            name=data.name,
            slug=slug,
            description=data.description,
            user_id=user.id,
        )

        # Creator automatically becomes project owner with can_approve=True
        await MemberRepository.add_member(
            session=session,
            project_id=project.id,
            user_id=user.id,
            role="owner",
            can_approve=True,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(user.id),
            action="project.created",
            target_type="project",
            target_id=str(project.id),
            project_id=project.id,
            payload={"name": project.name, "slug": project.slug},
        )
        await session.commit()
        await session.refresh(project)
        return project

    @staticmethod
    async def update_project(
        session: AsyncSession,
        project: Project,
        data: ProjectUpdateRequest,
        user: User,
    ) -> Project:
        updated = await ProjectRepository.update(
            session=session,
            project=project,
            name=data.name,
            description=data.description,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(user.id),
            action="project.updated",
            target_type="project",
            target_id=str(project.id),
            project_id=project.id,
            payload={"name": updated.name},
        )
        await session.commit()
        await session.refresh(updated)
        return updated

    @staticmethod
    async def delete_project(
        session: AsyncSession, project: Project, user: User
    ) -> None:
        project_id = project.id
        await ProjectRepository.delete(session, project)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(user.id),
            action="project.deleted",
            target_type="project",
            target_id=str(project_id),
            project_id=project_id,
        )
        await session.commit()

    @staticmethod
    async def add_member(
        session: AsyncSession,
        project: Project,
        data: ProjectMemberCreateRequest,
        actor: User,
    ) -> ProjectMember:
        target_user: Optional[User] = None
        if data.user_id:
            target_user = await UserRepository.get_by_id(session, data.user_id)
        elif data.email:
            target_user = await UserRepository.get_by_email(session, data.email)

        if not target_user:
            raise EntityNotFoundError("Target user not found")

        existing_member = await MemberRepository.get_member(
            session, project.id, target_user.id
        )
        if existing_member:
            raise ConflictError("User is already a member of this project")

        can_approve = data.can_approve
        if can_approve is None:
            can_approve = data.role in ("owner", "admin")

        member = await MemberRepository.add_member(
            session=session,
            project_id=project.id,
            user_id=target_user.id,
            role=data.role,
            can_approve=can_approve,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="project.member_added",
            target_type="project_member",
            target_id=str(target_user.id),
            project_id=project.id,
            payload={
                "user_id": str(target_user.id),
                "email": target_user.email,
                "role": data.role,
                "can_approve": can_approve,
            },
        )
        await session.commit()
        await session.refresh(member)
        return member

    @staticmethod
    async def remove_member(
        session: AsyncSession,
        project: Project,
        target_user_id: uuid.UUID,
        actor: User,
    ) -> None:
        member = await MemberRepository.get_member(
            session, project.id, target_user_id
        )
        if not member:
            raise EntityNotFoundError("Member not found in this project")

        if member.role == "owner":
            # Check if there is another owner
            members = await MemberRepository.list_members(session, project.id)
            owners = [m for m in members if m.role == "owner"]
            if len(owners) <= 1:
                raise ForbiddenError("Cannot remove the sole owner of a project")

        await MemberRepository.remove_member(session, project.id, target_user_id)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="project.member_removed",
            target_type="project_member",
            target_id=str(target_user_id),
            project_id=project.id,
        )
        await session.commit()

    @staticmethod
    async def create_api_key(
        session: AsyncSession,
        project: Project,
        data: ApiKeyCreateRequest,
        actor: User,
    ) -> ApiKeyCreatedResponse:
        raw_key, key_prefix, hashed_key = generate_api_key()
        api_key = await ApiKeyRepository.create_key(
            session=session,
            project_id=project.id,
            name=data.name,
            key_prefix=key_prefix,
            hashed_key=hashed_key,
            scopes=data.scopes,
            user_id=actor.id,
            expires_at=data.expires_at,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="api_key.created",
            target_type="api_key",
            target_id=str(api_key.id),
            project_id=project.id,
            payload={
                "name": api_key.name,
                "key_prefix": api_key.key_prefix,
                "scopes": api_key.scopes,
            },
        )
        await session.commit()
        await session.refresh(api_key)

        return ApiKeyCreatedResponse(
            id=api_key.id,
            project_id=api_key.project_id,
            name=api_key.name,
            key_prefix=api_key.key_prefix,
            raw_key=raw_key,
            scopes=api_key.scopes,
            is_active=api_key.is_active,
            expires_at=api_key.expires_at,
            created_at=api_key.created_at,
        )

    @staticmethod
    async def revoke_api_key(
        session: AsyncSession,
        project: Project,
        key_id: uuid.UUID,
        actor: User,
    ) -> None:
        key = await ApiKeyRepository.get_by_id(session, project.id, key_id)
        if not key:
            raise EntityNotFoundError("API key not found")

        await ApiKeyRepository.revoke_key(session, project.id, key_id)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="api_key.revoked",
            target_type="api_key",
            target_id=str(key_id),
            project_id=project.id,
            payload={"key_prefix": key.key_prefix},
        )
        await session.commit()
