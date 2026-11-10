from datetime import datetime
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
import uuid
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.agents.models import Agent, AgentVersion, ModelProvider


def canonical_config_hash(config: Dict[str, Any]) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ModelProviderRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession, provider_id: uuid.UUID
    ) -> Optional[ModelProvider]:
        stmt = select(ModelProvider).where(ModelProvider.id == provider_id)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_project(
        session: AsyncSession, project_id: Optional[uuid.UUID] = None
    ) -> List[ModelProvider]:
        stmt = select(ModelProvider).where(
            or_(
                ModelProvider.project_id == project_id,
                ModelProvider.project_id.is_(None),
            )
        ).order_by(ModelProvider.created_at.desc())
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def create(
        session: AsyncSession,
        name: str,
        provider_type: str,
        project_id: Optional[uuid.UUID] = None,
        base_url: Optional[str] = None,
        api_key_env_var: Optional[str] = None,
        price_table: Optional[Dict[str, Any]] = None,
    ) -> ModelProvider:
        provider = ModelProvider(
            name=name,
            provider_type=provider_type,
            project_id=project_id,
            base_url=base_url,
            api_key_env_var=api_key_env_var,
            price_table=price_table or {},
            is_active=True,
        )
        session.add(provider)
        await session.flush()
        return provider

    @staticmethod
    async def update(
        session: AsyncSession,
        provider: ModelProvider,
        name: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key_env_var: Optional[str] = None,
        price_table: Optional[Dict[str, Any]] = None,
        is_active: Optional[bool] = None,
    ) -> ModelProvider:
        if name is not None:
            provider.name = name
        if base_url is not None:
            provider.base_url = base_url
        if api_key_env_var is not None:
            provider.api_key_env_var = api_key_env_var
        if price_table is not None:
            provider.price_table = price_table
        if is_active is not None:
            provider.is_active = is_active
        await session.flush()
        return provider

    @staticmethod
    async def delete(session: AsyncSession, provider: ModelProvider) -> None:
        await session.delete(provider)
        await session.flush()


class AgentRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession, project_id: uuid.UUID, agent_id: uuid.UUID
    ) -> Optional[Agent]:
        stmt = select(Agent).where(
            Agent.project_id == project_id,
            Agent.id == agent_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_slug(
        session: AsyncSession, project_id: uuid.UUID, slug: str
    ) -> Optional[Agent]:
        stmt = select(Agent).where(
            Agent.project_id == project_id,
            Agent.slug == slug,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_project(
        session: AsyncSession,
        project_id: uuid.UUID,
        limit: int = 50,
        cursor: Optional[datetime] = None,
    ) -> Tuple[List[Agent], bool]:
        stmt = select(Agent).where(Agent.project_id == project_id)
        if cursor is not None:
            stmt = stmt.where(Agent.created_at < cursor)
        stmt = stmt.order_by(Agent.created_at.desc()).limit(limit + 1)
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

        has_more = len(rows) > limit
        items = rows[:limit]
        return items, has_more

    @staticmethod
    async def create(
        session: AsyncSession,
        project_id: uuid.UUID,
        name: str,
        slug: str,
        adapter_type: str,
        user_id: uuid.UUID,
        description: Optional[str] = None,
    ) -> Agent:
        agent = Agent(
            project_id=project_id,
            name=name,
            slug=slug,
            adapter_type=adapter_type,
            created_by_user_id=user_id,
            description=description,
            is_active=True,
        )
        session.add(agent)
        await session.flush()
        return agent

    @staticmethod
    async def update(
        session: AsyncSession,
        agent: Agent,
        name: Optional[str] = None,
        description: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Agent:
        if name is not None:
            agent.name = name
        if description is not None:
            agent.description = description
        if is_active is not None:
            agent.is_active = is_active
        await session.flush()
        return agent

    @staticmethod
    async def delete(session: AsyncSession, agent: Agent) -> None:
        await session.delete(agent)
        await session.flush()


class AgentVersionRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession, agent_id: uuid.UUID, version_id: uuid.UUID
    ) -> Optional[AgentVersion]:
        stmt = select(AgentVersion).where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.id == version_id,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_by_hash(
        session: AsyncSession, agent_id: uuid.UUID, config_hash: str
    ) -> Optional[AgentVersion]:
        stmt = select(AgentVersion).where(
            AgentVersion.agent_id == agent_id,
            AgentVersion.config_hash == config_hash,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_agent(
        session: AsyncSession, agent_id: uuid.UUID
    ) -> List[AgentVersion]:
        stmt = (
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.version_number.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def create_version(
        session: AsyncSession,
        agent_id: uuid.UUID,
        config: Dict[str, Any],
        config_hash: str,
        user_id: uuid.UUID,
        model_provider_id: Optional[uuid.UUID] = None,
    ) -> AgentVersion:
        # Determine next version number
        stmt = select(func.coalesce(func.max(AgentVersion.version_number), 0)).where(
            AgentVersion.agent_id == agent_id
        )
        max_ver = (await session.execute(stmt)).scalar_one()
        version_number = max_ver + 1

        version = AgentVersion(
            agent_id=agent_id,
            version_number=version_number,
            config=config,
            config_hash=config_hash,
            model_provider_id=model_provider_id,
            created_by_user_id=user_id,
        )
        session.add(version)
        await session.flush()
        return version
