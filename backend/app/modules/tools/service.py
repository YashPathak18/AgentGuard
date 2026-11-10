from typing import Any, Dict, Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import ConflictError, EntityNotFoundError
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.models import User
from backend.app.modules.tools.models import ToolDefinition
from backend.app.modules.tools.repository import ToolRepository
from backend.app.modules.tools.schemas import ToolCreateRequest, ToolUpdateRequest


class ToolService:
    @staticmethod
    async def create_tool(
        session: AsyncSession,
        project_id: uuid.UUID,
        data: ToolCreateRequest,
        actor: User,
    ) -> ToolDefinition:
        existing = await ToolRepository.get_latest_by_name(session, project_id, data.name)
        if existing:
            raise ConflictError(f"Tool with name '{data.name}' already exists in this project.")

        tool = ToolDefinition(
            project_id=project_id,
            name=data.name,
            version=1,
            description=data.description,
            parameters_schema=data.parameters_schema,
            output_schema=data.output_schema,
            executor_type=data.executor_type,
            executor_config=data.executor_config,
            output_trust=data.output_trust,
            is_side_effect=data.is_side_effect,
            is_active=True,
        )
        tool = await ToolRepository.create(session, tool)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="tool.created",
            target_type="tool_definition",
            target_id=str(tool.id),
            project_id=project_id,
            payload={
                "name": tool.name,
                "version": tool.version,
                "executor_type": tool.executor_type,
                "output_trust": tool.output_trust,
                "is_side_effect": tool.is_side_effect,
            },
        )
        await session.commit()
        await session.refresh(tool)
        return tool

    @staticmethod
    async def update_tool(
        session: AsyncSession,
        tool: ToolDefinition,
        data: ToolUpdateRequest,
        actor: User,
    ) -> ToolDefinition:
        # Check if version-triggering fields changed
        trust_changed = data.output_trust is not None and data.output_trust != tool.output_trust
        side_effect_changed = (
            data.is_side_effect is not None and data.is_side_effect != tool.is_side_effect
        )
        executor_changed = (
            data.executor_type is not None and data.executor_type != tool.executor_type
        )

        requires_new_version = trust_changed or side_effect_changed or executor_changed

        if requires_new_version:
            max_ver = await ToolRepository.get_max_version(session, tool.project_id, tool.name)
            new_tool = ToolDefinition(
                project_id=tool.project_id,
                name=tool.name,
                version=max_ver + 1,
                description=data.description if data.description is not None else tool.description,
                parameters_schema=data.parameters_schema
                if data.parameters_schema is not None
                else tool.parameters_schema,
                output_schema=data.output_schema
                if data.output_schema is not None
                else tool.output_schema,
                executor_type=data.executor_type
                if data.executor_type is not None
                else tool.executor_type,
                executor_config=data.executor_config
                if data.executor_config is not None
                else tool.executor_config,
                output_trust=data.output_trust
                if data.output_trust is not None
                else tool.output_trust,
                is_side_effect=data.is_side_effect
                if data.is_side_effect is not None
                else tool.is_side_effect,
                is_active=data.is_active if data.is_active is not None else tool.is_active,
            )
            new_tool = await ToolRepository.create(session, new_tool)

            await AuditWriter.record_event(
                session=session,
                actor_type="user",
                actor_id=str(actor.id),
                action="tool.version_created",
                target_type="tool_definition",
                target_id=str(new_tool.id),
                project_id=tool.project_id,
                payload={
                    "name": new_tool.name,
                    "previous_version": tool.version,
                    "new_version": new_tool.version,
                    "reason": "security_or_executor_change",
                    "trust_changed": trust_changed,
                    "side_effect_changed": side_effect_changed,
                    "executor_changed": executor_changed,
                },
            )
            await session.commit()
            await session.refresh(new_tool)
            return new_tool
        else:
            # In-place metadata update
            if data.description is not None:
                tool.description = data.description
            if data.parameters_schema is not None:
                tool.parameters_schema = data.parameters_schema
            if data.output_schema is not None:
                tool.output_schema = data.output_schema
            if data.executor_config is not None:
                tool.executor_config = data.executor_config
            if data.is_active is not None:
                tool.is_active = data.is_active

            await AuditWriter.record_event(
                session=session,
                actor_type="user",
                actor_id=str(actor.id),
                action="tool.updated",
                target_type="tool_definition",
                target_id=str(tool.id),
                project_id=tool.project_id,
                payload={"name": tool.name, "version": tool.version},
            )
            await session.commit()
            await session.refresh(tool)
            return tool

    @staticmethod
    async def delete_tool(
        session: AsyncSession,
        tool: ToolDefinition,
        actor: User,
    ) -> None:
        tool.is_active = False
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="tool.deactivated",
            target_type="tool_definition",
            target_id=str(tool.id),
            project_id=tool.project_id,
            payload={"name": tool.name, "version": tool.version},
        )
        await session.commit()
