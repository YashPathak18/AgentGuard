from datetime import datetime, timezone
from typing import List, Optional, Tuple
import uuid
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.modules.projects.models import ApiKey, Project, ProjectMember


class ProjectRepository:
    @staticmethod
    async def get_by_id(session: AsyncSession, project_id: uuid.UUID) -> Optional[Project]:
        stmt = select(Project).where(Project.id == project_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_slug(session: AsyncSession, slug: str) -> Optional[Project]:
        stmt = select(Project).where(Project.slug == slug)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_user(
        session: AsyncSession,
        user_id: uuid.UUID,
        is_admin: bool = False,
        limit: int = 50,
        cursor: Optional[datetime] = None,
    ) -> Tuple[List[Project], bool]:
        stmt = select(Project)
        if not is_admin:
            stmt = stmt.join(ProjectMember, ProjectMember.project_id == Project.id).where(
                ProjectMember.user_id == user_id
            )
        if cursor is not None:
            stmt = stmt.where(Project.created_at < cursor)

        stmt = stmt.order_by(Project.created_at.desc()).limit(limit + 1)
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

        has_more = len(rows) > limit
        items = rows[:limit]
        return items, has_more

    @staticmethod
    async def create(
        session: AsyncSession,
        name: str,
        slug: str,
        description: Optional[str],
        user_id: uuid.UUID,
    ) -> Project:
        project = Project(
            name=name,
            slug=slug,
            description=description,
            created_by_user_id=user_id,
        )
        session.add(project)
        await session.flush()
        return project

    @staticmethod
    async def update(
        session: AsyncSession,
        project: Project,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Project:
        if name is not None:
            project.name = name
        if description is not None:
            project.description = description
        await session.flush()
        return project

    @staticmethod
    async def delete(session: AsyncSession, project: Project) -> None:
        await session.delete(project)
        await session.flush()


class MemberRepository:
    @staticmethod
    async def get_member(
        session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
    ) -> Optional[ProjectMember]:
        stmt = (
            select(ProjectMember)
            .where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user_id,
            )
            .options(selectinload(ProjectMember.user))
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_members(
        session: AsyncSession, project_id: uuid.UUID
    ) -> List[ProjectMember]:
        stmt = (
            select(ProjectMember)
            .where(ProjectMember.project_id == project_id)
            .options(selectinload(ProjectMember.user))
            .order_by(ProjectMember.created_at.asc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def add_member(
        session: AsyncSession,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
        can_approve: bool,
    ) -> ProjectMember:
        member = ProjectMember(
            project_id=project_id,
            user_id=user_id,
            role=role,
            can_approve=can_approve,
        )
        session.add(member)
        await session.flush()
        return member

    @staticmethod
    async def remove_member(
        session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
    ) -> None:
        stmt = delete(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
        await session.execute(stmt)
        await session.flush()


class ApiKeyRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession, project_id: uuid.UUID, key_id: uuid.UUID
    ) -> Optional[ApiKey]:
        stmt = select(ApiKey).where(
            ApiKey.project_id == project_id,
            ApiKey.id == key_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_hashed_key(
        session: AsyncSession, hashed_key: str
    ) -> Optional[ApiKey]:
        stmt = (
            select(ApiKey)
            .where(
                ApiKey.hashed_key == hashed_key,
                ApiKey.is_active == True,  # noqa: E712
            )
            .options(selectinload(ApiKey.project))
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_keys(
        session: AsyncSession, project_id: uuid.UUID
    ) -> List[ApiKey]:
        stmt = (
            select(ApiKey)
            .where(ApiKey.project_id == project_id)
            .order_by(ApiKey.created_at.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def create_key(
        session: AsyncSession,
        project_id: uuid.UUID,
        name: str,
        key_prefix: str,
        hashed_key: str,
        scopes: List[str],
        user_id: uuid.UUID,
        expires_at: Optional[datetime] = None,
    ) -> ApiKey:
        key = ApiKey(
            project_id=project_id,
            name=name,
            key_prefix=key_prefix,
            hashed_key=hashed_key,
            scopes=scopes,
            created_by_user_id=user_id,
            is_active=True,
            expires_at=expires_at,
        )
        session.add(key)
        await session.flush()
        return key

    @staticmethod
    async def revoke_key(
        session: AsyncSession, project_id: uuid.UUID, key_id: uuid.UUID
    ) -> None:
        stmt = (
            update(ApiKey)
            .where(ApiKey.project_id == project_id, ApiKey.id == key_id)
            .values(is_active=False)
        )
        await session.execute(stmt)
        await session.flush()

    @staticmethod
    async def update_last_used(session: AsyncSession, key_id: uuid.UUID) -> None:
        stmt = (
            update(ApiKey)
            .where(ApiKey.id == key_id)
            .values(last_used_at=datetime.now(timezone.utc))
        )
        await session.execute(stmt)
        await session.flush()
