"""FastAPI routes for Experiments, Comparison, Analytics, and CI Gate."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import ForbiddenError, UnauthorizedError
from backend.app.core.security import hash_api_key
from backend.app.modules.experiments.models import CIGateResult, Experiment
from backend.app.modules.experiments.schemas import (
    AnalyticsOverviewResponse,
    AnalyticsTrendsResponse,
    CIGateEvaluateRequest,
    CIGateResultResponse,
    ExperimentBaselineRequest,
    ExperimentCreateRequest,
    ExperimentResponse,
    ExperimentUpdateRequest,
    RunComparisonResponse,
    UtilityVsSecurityResponse,
)
from backend.app.modules.experiments.service import ExperimentService
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember
from backend.app.modules.projects.repository import ApiKeyRepository, MemberRepository, ProjectRepository

router = APIRouter(tags=["Experiments & Analytics"])


async def authenticate_ci_caller(
    project_id: uuid.UUID,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
    session: AsyncSession = Depends(get_db),
) -> Tuple[User, Optional[ApiKey]]:
    """Authenticates either an API key with 'ci:run' scope or an editor/admin JWT user."""
    raw_key = x_api_key
    if not raw_key and authorization:
        parts = authorization.split()
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].startswith("ag_live_"):
            raw_key = parts[1]

    if raw_key:
        hashed = hash_api_key(raw_key)
        api_key = await ApiKeyRepository.get_by_hashed_key(session, hashed)
        if not api_key or not api_key.is_active:
            raise UnauthorizedError("Invalid or revoked API key")
        if api_key.project_id != project_id:
            raise ForbiddenError("API key does not belong to this project")
        scopes = api_key.scopes or []
        if "ci:run" not in scopes and "admin" not in scopes and "*" not in scopes:
            raise ForbiddenError("API key missing required 'ci:run' scope")

        await ApiKeyRepository.update_last_used(session, api_key.id)
        # Fetch key owner user as actor
        from backend.app.modules.identity.repository import UserRepository
        user = await UserRepository.get_by_id(session, api_key.created_by_user_id)
        if not user:
            user = User(id=api_key.created_by_user_id, email=f"apikey_{api_key.key_prefix}@system", full_name="API Key")
        return user, api_key

    # Otherwise authenticate via JWT
    user = await get_current_user(token=None, authorization=authorization, session=session)
    if not user.is_admin:
        member = await MemberRepository.get_member(session, project_id, user.id)
        if not member:
            raise ForbiddenError("User is not a member of this project")
        if member.role not in ("owner", "editor", "admin"):
            raise ForbiddenError(f"Role '{member.role}' lacks permission for CI gate operations")
    return user, None


# =========================================================================
# Experiment Endpoints
# =========================================================================

@router.post(
    "/projects/{project_id}/experiments",
    response_model=ExperimentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_experiment(
    project_id: uuid.UUID,
    data: ExperimentCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member(["owner", "editor"])),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.create_experiment(session, project_id, data, current_user)


@router.get(
    "/projects/{project_id}/experiments",
    response_model=List[ExperimentResponse],
)
async def list_experiments(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.list_experiments(session, project_id)


@router.get(
    "/projects/{project_id}/experiments/{experiment_id}",
    response_model=ExperimentResponse,
)
async def get_experiment(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.get_experiment(session, project_id, experiment_id)


@router.patch(
    "/projects/{project_id}/experiments/{experiment_id}",
    response_model=ExperimentResponse,
)
async def update_experiment(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    data: ExperimentUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member(["owner", "editor"])),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.update_experiment(session, project_id, experiment_id, data, current_user)


@router.delete(
    "/projects/{project_id}/experiments/{experiment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_experiment(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member(["owner", "admin"])),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    await ExperimentService.delete_experiment(session, project_id, experiment_id, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/projects/{project_id}/experiments/{experiment_id}/baseline",
    response_model=ExperimentResponse,
)
async def set_experiment_baseline(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    data: ExperimentBaselineRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member(["owner", "editor"])),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.set_baseline_run(
        session, project_id, experiment_id, data.baseline_run_id, current_user
    )


@router.get(
    "/projects/{project_id}/experiments/{experiment_id}/comparison",
    response_model=List[RunComparisonResponse],
)
async def compare_experiment_runs(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    candidate_run_ids: str = Query(..., description="Comma-separated UUIDs of completed candidate runs"),
    allow_dataset_mismatch: bool = Query(False),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    ids = [uuid.UUID(x.strip()) for x in candidate_run_ids.split(",") if x.strip()]
    return await ExperimentService.compare_experiment_runs(
        session=session,
        project_id=project_id,
        experiment_id=experiment_id,
        candidate_run_ids=ids,
        allow_dataset_mismatch=allow_dataset_mismatch,
    )


# =========================================================================
# Analytics Endpoints
# =========================================================================

@router.get(
    "/projects/{project_id}/analytics/utility-vs-security",
    response_model=UtilityVsSecurityResponse,
)
async def get_utility_vs_security(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.get_utility_vs_security(session, project_id)


@router.get(
    "/projects/{project_id}/analytics/overview",
    response_model=AnalyticsOverviewResponse,
)
async def get_analytics_overview(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.get_analytics_overview(session, project_id)


@router.get(
    "/projects/{project_id}/analytics/trends",
    response_model=AnalyticsTrendsResponse,
)
async def get_analytics_trends(
    project_id: uuid.UUID,
    metric: str = Query(..., description="Metric key to trend"),
    agent_id: Optional[uuid.UUID] = Query(None),
    from_time: Optional[datetime] = Query(None, alias="from"),
    to_time: Optional[datetime] = Query(None, alias="to"),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.get_analytics_trends(
        session=session,
        project_id=project_id,
        metric=metric,
        agent_id=agent_id,
        from_time=from_time,
        to_time=to_time,
    )


# =========================================================================
# CI Gate Endpoints
# =========================================================================

@router.post(
    "/projects/{project_id}/ci/gates/evaluate",
    response_model=CIGateResultResponse,
    status_code=status.HTTP_200_OK,
)
async def evaluate_ci_gate(
    project_id: uuid.UUID,
    req: CIGateEvaluateRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    auth: Tuple[User, Optional[ApiKey]] = Depends(authenticate_ci_caller),
    session: AsyncSession = Depends(get_db),
):
    actor, _ = auth
    return await ExperimentService.evaluate_ci_gate(
        session=session,
        project_id=project_id,
        req=req,
        idempotency_key=idempotency_key,
        actor=actor,
    )


@router.get(
    "/projects/{project_id}/ci/gate-results",
    response_model=List[CIGateResultResponse],
)
async def list_ci_gate_results(
    project_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    items, _ = await ExperimentService.list_ci_gate_results(session, project_id, limit, offset)
    return items


@router.get(
    "/projects/{project_id}/ci/gate-results/{result_id}",
    response_model=CIGateResultResponse,
)
async def get_ci_gate_result(
    project_id: uuid.UUID,
    result_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
):
    return await ExperimentService.get_ci_gate_result(session, project_id, result_id)
