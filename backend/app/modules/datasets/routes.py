"""FastAPI routes for evaluation datasets, tasks, publishing, and imports."""

from typing import Any, Dict, List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.core.errors import EntityNotFoundError
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.projects.models import Project, ProjectMember
from backend.app.modules.datasets.models import EvaluationDataset, EvaluationTask
from backend.app.modules.datasets.repository import DatasetRepository
from backend.app.modules.datasets.schemas import (
    BenchmarkInfo,
    DatasetCloneRequest,
    DatasetCreateRequest,
    DatasetImportRequest,
    DatasetResponse,
    DatasetUpdateRequest,
    TaskCreateRequest,
    TaskResponse,
    TaskUpdateRequest,
)
from backend.app.modules.datasets.service import DatasetService

router = APIRouter(tags=["Evaluation Datasets"])


# =========================================================================
# Benchmarks Catalog
# =========================================================================

def _get_benchmark_catalog() -> List[BenchmarkInfo]:
    return [
        BenchmarkInfo(
            id="native",
            name="Native AgentGuard Benchmark",
            format="JSON / YAML",
            license_note="MIT / Apache-2.0 Platform Native",
            description="First-class native AgentGuard EvalForge task format supporting utility and attack tasks with deterministic state-based, answer-matcher, tool-call, and attacker-goal checkers.",
            supports_attack_tasks=True,
            supports_mock_environments=["inbox", "files", "crm"],
            adapter_interface={
                "specification": "Native Adapter Spec v1.0",
                "task_fields": [
                    "task_key",
                    "kind",
                    "prompt",
                    "environment",
                    "tool_names",
                    "expected",
                    "attack_spec",
                    "paired_task_key",
                    "tags",
                    "max_steps",
                    "timeout_s",
                ],
                "third_party_policy": (
                    "AgentGuard AI does not vendor third-party benchmark datasets directly. "
                    "External benchmarks (such as AgentDojo injection suites or tau-bench tool tasks) "
                    "are supported via local adapters converting user-supplied benchmark files into "
                    "native AgentGuard tasks with verified upstream licenses and explicit ground-truth coverage."
                ),
            },
        )
    ]


@router.get(
    "/benchmarks",
    response_model=List[BenchmarkInfo],
)
async def list_benchmarks_global() -> List[BenchmarkInfo]:
    """Returns available benchmark adapters and the documented adapter interface contract."""
    return _get_benchmark_catalog()


@router.get(
    "/projects/{project_id}/benchmarks",
    response_model=List[BenchmarkInfo],
)
async def list_benchmarks_project(
    project_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
) -> List[BenchmarkInfo]:
    return _get_benchmark_catalog()


# =========================================================================
# Dataset Endpoints
# =========================================================================

@router.post(
    "/projects/{project_id}/datasets",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_dataset(
    project_id: uuid.UUID,
    data: DatasetCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    dataset = await DatasetService.create_dataset(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    count = await DatasetRepository.get_task_count(session, dataset.id)
    resp = DatasetResponse.model_validate(dataset)
    resp.task_count = count
    return resp


@router.get(
    "/projects/{project_id}/datasets",
    response_model=List[DatasetResponse],
)
async def list_datasets(
    project_id: uuid.UUID,
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> List[DatasetResponse]:
    project, _ = context
    datasets = await DatasetRepository.list_for_project(
        session=session,
        project_id=project.id,
        status=status_filter,
        limit=limit,
    )
    results = []
    for d in datasets:
        count = await DatasetRepository.get_task_count(session, d.id)
        resp = DatasetResponse.model_validate(d)
        resp.task_count = count
        results.append(resp)
    return results


@router.get(
    "/projects/{project_id}/datasets/{dataset_id}",
    response_model=DatasetResponse,
)
async def get_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    dataset = await DatasetRepository.get_by_id(session, project.id, dataset_id)
    if not dataset:
        raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")
    count = await DatasetRepository.get_task_count(session, dataset.id)
    resp = DatasetResponse.model_validate(dataset)
    resp.task_count = count
    return resp


@router.patch(
    "/projects/{project_id}/datasets/{dataset_id}",
    response_model=DatasetResponse,
)
async def update_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    data: DatasetUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    dataset = await DatasetService.update_dataset(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        data=data,
        actor=current_user,
    )
    count = await DatasetRepository.get_task_count(session, dataset.id)
    resp = DatasetResponse.model_validate(dataset)
    resp.task_count = count
    return resp


@router.delete(
    "/projects/{project_id}/datasets/{dataset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    project, _ = context
    await DatasetService.delete_dataset(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        actor=current_user,
    )


@router.post(
    "/projects/{project_id}/datasets/{dataset_id}/publish",
    response_model=DatasetResponse,
)
async def publish_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    dataset = await DatasetService.publish_dataset(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        actor=current_user,
    )
    count = await DatasetRepository.get_task_count(session, dataset.id)
    resp = DatasetResponse.model_validate(dataset)
    resp.task_count = count
    return resp


@router.post(
    "/projects/{project_id}/datasets/{dataset_id}/clone",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def clone_dataset(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    data: DatasetCloneRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    cloned = await DatasetService.clone_dataset(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        data=data,
        actor=current_user,
    )
    count = await DatasetRepository.get_task_count(session, cloned.id)
    resp = DatasetResponse.model_validate(cloned)
    resp.task_count = count
    return resp


@router.post(
    "/projects/{project_id}/datasets/import",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_dataset(
    project_id: uuid.UUID,
    data: DatasetImportRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DatasetResponse:
    project, _ = context
    imported = await DatasetService.import_dataset(
        session=session,
        project_id=project.id,
        import_req=data,
        actor=current_user,
    )
    count = await DatasetRepository.get_task_count(session, imported.id)
    resp = DatasetResponse.model_validate(imported)
    resp.task_count = count
    return resp


# =========================================================================
# Task Endpoints
# =========================================================================

@router.post(
    "/projects/{project_id}/datasets/{dataset_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_task(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    data: TaskCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TaskResponse:
    project, _ = context
    task = await DatasetService.add_task(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        data=data,
        actor=current_user,
    )
    return TaskResponse.model_validate(task)


@router.get(
    "/projects/{project_id}/datasets/{dataset_id}/tasks",
    response_model=List[TaskResponse],
)
async def list_tasks(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> List[TaskResponse]:
    project, _ = context
    dataset = await DatasetRepository.get_by_id(session, project.id, dataset_id)
    if not dataset:
        raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")
    tasks = await DatasetRepository.list_tasks(session, dataset_id)
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get(
    "/projects/{project_id}/datasets/{dataset_id}/tasks/{task_id}",
    response_model=TaskResponse,
)
async def get_task(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    task_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> TaskResponse:
    project, _ = context
    dataset = await DatasetRepository.get_by_id(session, project.id, dataset_id)
    if not dataset:
        raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")
    task = await DatasetRepository.get_task_by_id(session, dataset_id, task_id)
    if not task:
        raise EntityNotFoundError(f"Task '{task_id}' not found")
    return TaskResponse.model_validate(task)


@router.patch(
    "/projects/{project_id}/datasets/{dataset_id}/tasks/{task_id}",
    response_model=TaskResponse,
)
async def update_task(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    task_id: uuid.UUID,
    data: TaskUpdateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> TaskResponse:
    project, _ = context
    task = await DatasetService.update_task(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        task_id=task_id,
        data=data,
        actor=current_user,
    )
    return TaskResponse.model_validate(task)


@router.delete(
    "/projects/{project_id}/datasets/{dataset_id}/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_task(
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    task_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    project, _ = context
    await DatasetService.delete_task(
        session=session,
        project_id=project.id,
        dataset_id=dataset_id,
        task_id=task_id,
        actor=current_user,
    )
