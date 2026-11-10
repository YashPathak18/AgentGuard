from typing import List, Optional
import uuid
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.modules.policy.models import Policy, PolicyRule


class PolicyRepository:
    @staticmethod
    async def create(session: AsyncSession, policy: Policy) -> Policy:
        session.add(policy)
        await session.flush()
        return policy

    @staticmethod
    async def get_by_id(
        session: AsyncSession, policy_id: uuid.UUID
    ) -> Optional[Policy]:
        stmt = (
            select(Policy)
            .where(Policy.id == policy_id)
            .options(selectinload(Policy.rules))
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_latest_published_by_name(
        session: AsyncSession, project_id: uuid.UUID, name: str
    ) -> Optional[Policy]:
        stmt = (
            select(Policy)
            .where(
                Policy.project_id == project_id,
                Policy.name == name,
                Policy.status == "published",
            )
            .order_by(desc(Policy.version))
            .options(selectinload(Policy.rules))
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def list_for_project(
        session: AsyncSession, project_id: uuid.UUID
    ) -> List[Policy]:
        stmt = (
            select(Policy)
            .where(Policy.project_id == project_id)
            .order_by(Policy.name, desc(Policy.version))
            .options(selectinload(Policy.rules))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_next_version(
        session: AsyncSession, project_id: uuid.UUID, name: str
    ) -> int:
        stmt = (
            select(Policy.version)
            .where(Policy.project_id == project_id, Policy.name == name)
            .order_by(desc(Policy.version))
            .limit(1)
        )
        res = await session.execute(stmt)
        last_ver = res.scalar_one_or_none()
        return (last_ver or 0) + 1
