from typing import List, Optional
import uuid
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.tools.models import ToolDefinition


class ToolRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession, tool_id: uuid.UUID
    ) -> Optional[ToolDefinition]:
        stmt = select(ToolDefinition).where(ToolDefinition.id == tool_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_latest_by_name(
        session: AsyncSession, project_id: uuid.UUID, name: str
    ) -> Optional[ToolDefinition]:
        stmt = (
            select(ToolDefinition)
            .where(
                ToolDefinition.project_id == project_id,
                ToolDefinition.name == name,
                ToolDefinition.is_active == True,
            )
            .order_by(desc(ToolDefinition.version))
            .limit(1)
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_name_and_version(
        session: AsyncSession, project_id: uuid.UUID, name: str, version: int
    ) -> Optional[ToolDefinition]:
        stmt = select(ToolDefinition).where(
            ToolDefinition.project_id == project_id,
            ToolDefinition.name == name,
            ToolDefinition.version == version,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_max_version(
        session: AsyncSession, project_id: uuid.UUID, name: str
    ) -> int:
        stmt = (
            select(ToolDefinition.version)
            .where(
                ToolDefinition.project_id == project_id,
                ToolDefinition.name == name,
            )
            .order_by(desc(ToolDefinition.version))
            .limit(1)
        )
        res = await session.execute(stmt)
        val = res.scalar_one_or_none()
        return val if val is not None else 0

    @staticmethod
    async def list_for_project(
        session: AsyncSession,
        project_id: uuid.UUID,
        active_only: bool = True,
    ) -> List[ToolDefinition]:
        # Return latest version for each tool name
        # We can select all matching and deduplicate in Python by latest version
        stmt = (
            select(ToolDefinition)
            .where(ToolDefinition.project_id == project_id)
            .order_by(ToolDefinition.name, desc(ToolDefinition.version))
        )
        if active_only:
            stmt = stmt.where(ToolDefinition.is_active == True)

        res = await session.execute(stmt)
        all_tools = res.scalars().all()

        # Deduplicate to keep latest version per tool name
        latest_tools = {}
        for t in all_tools:
            if t.name not in latest_tools:
                latest_tools[t.name] = t
        return list(latest_tools.values())

    @staticmethod
    async def list_versions(
        session: AsyncSession, project_id: uuid.UUID, name: str
    ) -> List[ToolDefinition]:
        stmt = (
            select(ToolDefinition)
            .where(
                ToolDefinition.project_id == project_id,
                ToolDefinition.name == name,
            )
            .order_by(desc(ToolDefinition.version))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def create(
        session: AsyncSession, tool: ToolDefinition
    ) -> ToolDefinition:
        session.add(tool)
        await session.flush()
        return tool
