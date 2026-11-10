from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.projects.models import Project, ProjectMember
from backend.app.modules.tools.models import ToolDefinition
from backend.app.modules.tools.repository import ToolRepository
from backend.app.modules.tools.schemas import (
    ToolCreateRequest,
    ToolResponse,
    ToolUpdateRequest,
)
from backend.app.modules.tools.service import ToolService

router = APIRouter(prefix="/projects/{project_id}/tools", tags=["tools"])


@router.post("", response_model=ToolResponse, status_code=status.HTTP_201_CREATED)
async def create_tool(
    project_id: uuid.UUID,
    data: ToolCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ToolResponse:
    project, _ = context
    tool = await ToolService.create_tool(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    return ToolResponse.model_validate(tool)


@router.get("", response_model=List[ToolResponse])
async def list_tools(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ToolResponse]:
    project, _ = context
    tools = await ToolRepository.list_for_project(session, project.id, active_only=True)
    return [ToolResponse.model_validate(t) for t in tools]


@router.get("/{tool_id}", response_model=ToolResponse)
async def get_tool(
    project_id: uuid.UUID,
    tool_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> ToolResponse:
    project, _ = context
    tool = await ToolRepository.get_by_id(session, tool_id)
    if not tool or tool.project_id != project.id:
        raise EntityNotFoundError("Tool definition not found")
    return ToolResponse.model_validate(tool)


@router.patch("/{tool_id}", response_model=ToolResponse)
async def update_tool(
    project_id: uuid.UUID,
    tool_id: uuid.UUID,
    data: ToolUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ToolResponse:
    project, _ = context
    tool = await ToolRepository.get_by_id(session, tool_id)
    if not tool or tool.project_id != project.id:
        raise EntityNotFoundError("Tool definition not found")

    updated = await ToolService.update_tool(
        session=session,
        tool=tool,
        data=data,
        actor=current_user,
    )
    return ToolResponse.model_validate(updated)


@router.delete("/{tool_id}")
async def delete_tool(
    project_id: uuid.UUID,
    tool_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    tool = await ToolRepository.get_by_id(session, tool_id)
    if not tool or tool.project_id != project.id:
        raise EntityNotFoundError("Tool definition not found")

    await ToolService.delete_tool(session=session, tool=tool, actor=current_user)
    return {"detail": "Tool deactivated successfully"}


@router.get("/{tool_id}/versions", response_model=List[ToolResponse])
async def list_tool_versions(
    project_id: uuid.UUID,
    tool_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ToolResponse]:
    project, _ = context
    tool = await ToolRepository.get_by_id(session, tool_id)
    if not tool or tool.project_id != project.id:
        raise EntityNotFoundError("Tool definition not found")

    versions = await ToolRepository.list_versions(session, project.id, tool.name)
    return [ToolResponse.model_validate(v) for v in versions]
