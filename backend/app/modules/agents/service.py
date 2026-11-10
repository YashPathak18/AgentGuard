from typing import Any, Dict, List, Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import ConflictError, EntityNotFoundError
from backend.app.modules.agents.models import Agent, AgentVersion, ModelProvider
from backend.app.modules.agents.repository import (
    AgentRepository,
    AgentVersionRepository,
    ModelProviderRepository,
    canonical_config_hash,
)
from backend.app.modules.agents.schemas import (
    AgentCreateRequest,
    AgentUpdateRequest,
    AgentVersionCreateRequest,
    AgentVersionValidateRequest,
    AgentVersionValidateResponse,
    ModelProviderCreateRequest,
    ModelProviderUpdateRequest,
)
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.projects.models import Project
from backend.app.modules.projects.service import slugify


class AgentService:
    # ---------------- Model Providers ----------------

    @staticmethod
    async def create_provider(
        session: AsyncSession,
        project_id: uuid.UUID,
        data: ModelProviderCreateRequest,
        actor: User,
    ) -> ModelProvider:
        provider = await ModelProviderRepository.create(
            session=session,
            name=data.name,
            provider_type=data.provider_type,
            project_id=project_id,
            base_url=data.base_url,
            api_key_env_var=data.api_key_env_var,
            price_table=data.price_table,
        )
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="model_provider.created",
            target_type="model_provider",
            target_id=str(provider.id),
            project_id=project_id,
            payload={"name": provider.name, "provider_type": provider.provider_type},
        )
        await session.commit()
        await session.refresh(provider)
        return provider

    @staticmethod
    async def update_provider(
        session: AsyncSession,
        provider: ModelProvider,
        data: ModelProviderUpdateRequest,
        actor: User,
    ) -> ModelProvider:
        updated = await ModelProviderRepository.update(
            session=session,
            provider=provider,
            name=data.name,
            base_url=data.base_url,
            api_key_env_var=data.api_key_env_var,
            price_table=data.price_table,
            is_active=data.is_active,
        )
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="model_provider.updated",
            target_type="model_provider",
            target_id=str(updated.id),
            project_id=updated.project_id,
            payload={"name": updated.name},
        )
        await session.commit()
        await session.refresh(updated)
        return updated

    @staticmethod
    async def delete_provider(
        session: AsyncSession, provider: ModelProvider, actor: User
    ) -> None:
        provider_id = provider.id
        project_id = provider.project_id
        await ModelProviderRepository.delete(session, provider)
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="model_provider.deleted",
            target_type="model_provider",
            target_id=str(provider_id),
            project_id=project_id,
        )
        await session.commit()

    # ---------------- Agents ----------------

    @staticmethod
    async def create_agent(
        session: AsyncSession,
        project: Project,
        data: AgentCreateRequest,
        actor: User,
    ) -> Agent:
        slug = data.slug or slugify(data.name)
        if not slug:
            slug = f"agent-{uuid.uuid4().hex[:8]}"

        existing = await AgentRepository.get_by_slug(session, project.id, slug)
        if existing:
            raise ConflictError(f"An agent with slug '{slug}' already exists in this project")

        agent = await AgentRepository.create(
            session=session,
            project_id=project.id,
            name=data.name,
            slug=slug,
            adapter_type=data.adapter_type,
            user_id=actor.id,
            description=data.description,
        )
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="agent.created",
            target_type="agent",
            target_id=str(agent.id),
            project_id=project.id,
            payload={"name": agent.name, "adapter_type": agent.adapter_type},
        )
        await session.commit()
        await session.refresh(agent)
        return agent

    @staticmethod
    async def update_agent(
        session: AsyncSession, agent: Agent, data: AgentUpdateRequest, actor: User
    ) -> Agent:
        updated = await AgentRepository.update(
            session=session,
            agent=agent,
            name=data.name,
            description=data.description,
            is_active=data.is_active,
        )
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="agent.updated",
            target_type="agent",
            target_id=str(updated.id),
            project_id=updated.project_id,
            payload={"name": updated.name},
        )
        await session.commit()
        await session.refresh(updated)
        return updated

    @staticmethod
    async def delete_agent(
        session: AsyncSession, agent: Agent, actor: User
    ) -> None:
        agent_id = agent.id
        project_id = agent.project_id
        await AgentRepository.delete(session, agent)
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="agent.deleted",
            target_type="agent",
            target_id=str(agent_id),
            project_id=project_id,
        )
        await session.commit()

    # ---------------- Agent Versions (Deduplication & Immutability) ----------------

    @staticmethod
    async def create_version(
        session: AsyncSession,
        agent: Agent,
        data: AgentVersionCreateRequest,
        actor: User,
    ) -> tuple[AgentVersion, bool]:
        """Creates an agent version or returns existing version if identical config (dedupe).

        Returns (version, is_created).
        """
        config_hash = canonical_config_hash(data.config)

        # Check for existing version with identical configuration (deduplication)
        existing_version = await AgentVersionRepository.get_by_hash(
            session, agent.id, config_hash
        )
        if existing_version is not None:
            return existing_version, False

        # Validate model provider if specified
        if data.model_provider_id:
            provider = await ModelProviderRepository.get_by_id(
                session, data.model_provider_id
            )
            if not provider:
                raise EntityNotFoundError("Specified model provider not found")

        version = await AgentVersionRepository.create_version(
            session=session,
            agent_id=agent.id,
            config=data.config,
            config_hash=config_hash,
            user_id=actor.id,
            model_provider_id=data.model_provider_id,
        )

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="agent_version.created",
            target_type="agent_version",
            target_id=str(version.id),
            project_id=agent.project_id,
            payload={
                "agent_id": str(agent.id),
                "version_number": version.version_number,
                "config_hash": version.config_hash,
            },
        )
        await session.commit()
        await session.refresh(version)
        return version, True

    @staticmethod
    def validate_version_config(
        data: AgentVersionValidateRequest,
    ) -> AgentVersionValidateResponse:
        errors: List[str] = []
        cfg = data.config
        adapter_type = data.adapter_type or cfg.get("adapter_type")

        if not isinstance(cfg, dict):
            return AgentVersionValidateResponse(
                valid=False,
                config_hash="",
                errors=["Configuration must be a JSON object"],
            )

        config_hash = canonical_config_hash(cfg)

        if adapter_type == "python_callable":
            entrypoint = cfg.get("entrypoint")
            if not entrypoint or not isinstance(entrypoint, str) or ":" not in entrypoint:
                errors.append(
                    "python_callable requires a valid 'entrypoint' string in 'package.module:function' format"
                )

        elif adapter_type == "openai_compat":
            if "model" in cfg and not isinstance(cfg["model"], str):
                errors.append("'model' must be a string")

        elif adapter_type == "mock":
            if "plan" in cfg and not isinstance(cfg["plan"], list):
                errors.append("'plan' must be a list of step specifications")

        return AgentVersionValidateResponse(
            valid=len(errors) == 0,
            config_hash=config_hash,
            errors=errors,
        )
