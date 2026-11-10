from datetime import datetime
from typing import List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError
from backend.app.core.pagination import PaginatedResponse
from backend.app.modules.agents.models import Agent, AgentVersion, ModelProvider
from backend.app.modules.agents.repository import (
    AgentRepository,
    AgentVersionRepository,
    ModelProviderRepository,
)
from backend.app.modules.agents.schemas import (
    AgentCreateRequest,
    AgentResponse,
    AgentUpdateRequest,
    AgentVersionCreateRequest,
    AgentVersionResponse,
    AgentVersionValidateRequest,
    AgentVersionValidateResponse,
    ModelProviderCreateRequest,
    ModelProviderResponse,
    ModelProviderUpdateRequest,
)
from backend.app.modules.agents.service import AgentService
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import (
    get_project_context,
    require_project_member,
)
from backend.app.modules.projects.models import Project, ProjectMember

router = APIRouter(prefix="/projects/{project_id}", tags=["agents"])


# ---------------- Model Providers ----------------


@router.post(
    "/providers",
    response_model=ModelProviderResponse,
    status_code=status.HTTP_201_CREATED,
)
@router.post(
    "/model-providers",
    response_model=ModelProviderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_provider(
    project_id: uuid.UUID,
    data: ModelProviderCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ModelProviderResponse:
    project, _ = context
    provider = await AgentService.create_provider(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    return ModelProviderResponse.model_validate(provider)


@router.get("/providers", response_model=List[ModelProviderResponse])
@router.get("/model-providers", response_model=List[ModelProviderResponse])
async def list_providers(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[ModelProviderResponse]:
    project, _ = context
    providers = await ModelProviderRepository.list_for_project(
        session=session, project_id=project.id
    )
    return [ModelProviderResponse.model_validate(p) for p in providers]


@router.get("/providers/{provider_id}", response_model=ModelProviderResponse)
@router.get("/model-providers/{provider_id}", response_model=ModelProviderResponse)
async def get_provider(
    project_id: uuid.UUID,
    provider_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> ModelProviderResponse:
    project, _ = context
    provider = await ModelProviderRepository.get_by_id(session, provider_id)
    if not provider or (provider.project_id and provider.project_id != project.id):
        raise EntityNotFoundError("Model provider not found")
    return ModelProviderResponse.model_validate(provider)


@router.patch("/providers/{provider_id}", response_model=ModelProviderResponse)
@router.patch("/model-providers/{provider_id}", response_model=ModelProviderResponse)
async def update_provider(
    project_id: uuid.UUID,
    provider_id: uuid.UUID,
    data: ModelProviderUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ModelProviderResponse:
    project, _ = context
    provider = await ModelProviderRepository.get_by_id(session, provider_id)
    if not provider or (provider.project_id and provider.project_id != project.id):
        raise EntityNotFoundError("Model provider not found")
    updated = await AgentService.update_provider(
        session=session, provider=provider, data=data, actor=current_user
    )
    return ModelProviderResponse.model_validate(updated)


@router.delete("/providers/{provider_id}")
@router.delete("/model-providers/{provider_id}")
async def delete_provider(
    project_id: uuid.UUID,
    provider_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    provider = await ModelProviderRepository.get_by_id(session, provider_id)
    if not provider or (provider.project_id and provider.project_id != project.id):
        raise EntityNotFoundError("Model provider not found")
    await AgentService.delete_provider(session=session, provider=provider, actor=current_user)
    return {"detail": "Model provider deleted successfully"}


# ---------------- Agents ----------------


@router.post(
    "/agents",
    response_model=AgentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_agent(
    project_id: uuid.UUID,
    data: AgentCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AgentResponse:
    project, _ = context
    agent = await AgentService.create_agent(
        session=session, project=project, data=data, actor=current_user
    )
    return AgentResponse.model_validate(agent)


@router.get("/agents", response_model=PaginatedResponse[AgentResponse])
async def list_agents(
    project_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    cursor: Optional[datetime] = Query(None),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AgentResponse]:
    project, _ = context
    items, has_more = await AgentRepository.list_for_project(
        session=session,
        project_id=project.id,
        limit=limit,
        cursor=cursor,
    )
    next_cursor = items[-1].created_at.isoformat() if has_more and items else None
    return PaginatedResponse(
        items=[AgentResponse.model_validate(a) for a in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/agents/{agent_id}", response_model=AgentResponse)
async def get_agent(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> AgentResponse:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")
    return AgentResponse.model_validate(agent)


@router.patch("/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    data: AgentUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AgentResponse:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")
    updated = await AgentService.update_agent(
        session=session, agent=agent, data=data, actor=current_user
    )
    return AgentResponse.model_validate(updated)


@router.delete("/agents/{agent_id}")
async def delete_agent(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")
    await AgentService.delete_agent(session=session, agent=agent, actor=current_user)
    return {"detail": "Agent deleted successfully"}


# ---------------- Agent Versions (Deduplication & Validation) ----------------


@router.post(
    "/agents/{agent_id}/versions",
    response_model=AgentVersionResponse,
)
async def create_agent_version(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    data: AgentVersionCreateRequest,
    response: Response,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(allowed_roles=["owner", "editor", "admin"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AgentVersionResponse:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")

    version, is_created = await AgentService.create_version(
        session=session, agent=agent, data=data, actor=current_user
    )
    response.status_code = (
        status.HTTP_201_CREATED if is_created else status.HTTP_200_OK
    )
    return AgentVersionResponse.model_validate(version)


@router.get(
    "/agents/{agent_id}/versions",
    response_model=List[AgentVersionResponse],
)
async def list_agent_versions(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> List[AgentVersionResponse]:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")
    versions = await AgentVersionRepository.list_for_agent(session, agent.id)
    return [AgentVersionResponse.model_validate(v) for v in versions]


@router.get(
    "/agents/{agent_id}/versions/{version_id}",
    response_model=AgentVersionResponse,
)
async def get_agent_version(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    version_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> AgentVersionResponse:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")
    version = await AgentVersionRepository.get_by_id(session, agent.id, version_id)
    if not version:
        raise EntityNotFoundError("Agent version not found")
    return AgentVersionResponse.model_validate(version)


@router.post(
    "/agents/{agent_id}/versions/validate",
    response_model=AgentVersionValidateResponse,
)
async def validate_agent_version(
    project_id: uuid.UUID,
    agent_id: uuid.UUID,
    data: AgentVersionValidateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member()
    ),
    session: AsyncSession = Depends(get_db),
) -> AgentVersionValidateResponse:
    project, _ = context
    agent = await AgentRepository.get_by_id(session, project.id, agent_id)
    if not agent:
        raise EntityNotFoundError("Agent not found")

    # Inherit adapter_type if not provided
    if not data.adapter_type:
        data.adapter_type = agent.adapter_type

    return AgentService.validate_version_config(data)
