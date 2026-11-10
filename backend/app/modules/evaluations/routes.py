"""FastAPI routes for EvalForge evaluation runs, results, metrics, and reports."""

from typing import Any, Dict, List, Optional, Tuple
import uuid
from fastapi import APIRouter, Depends, Header, Query, Response, status
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
import sqlalchemy as sa

from backend.app.core.database import get_db
from backend.app.modules.evaluations.models import EvaluationRun, TaskResult
from backend.app.modules.evaluations.schemas import (
    RunCreateRequest,
    RunResponse,
    TaskResultDetailResponse,
    TaskResultResponse,
)
from backend.app.modules.evaluations.service import EvaluationService
from backend.app.modules.gateway.models import ExecutionTraceRecord, ToolCallRecord
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User
from backend.app.modules.projects.dependencies import require_project_member
from backend.app.modules.projects.models import Project, ProjectMember

router = APIRouter(tags=["Evaluation Runs"])


@router.post(
    "/projects/{project_id}/runs",
    response_model=RunResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_run(
    project_id: uuid.UUID,
    data: RunCreateRequest,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    """Creates a new evaluation run, snapshots config with hash, pre-creates task queue, and launches runner."""
    project, _ = context
    run = await EvaluationService.create_run(
        session=session,
        project_id=project.id,
        data=data,
        actor=current_user,
    )
    return RunResponse.model_validate(run)


@router.get(
    "/projects/{project_id}/runs",
    response_model=Dict[str, Any],
)
async def list_runs(
    project_id: uuid.UUID,
    agent_id: Optional[uuid.UUID] = Query(None),
    dataset_id: Optional[uuid.UUID] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    project, _ = context
    runs, total = await EvaluationService.list_runs(
        session=session,
        project_id=project.id,
        agent_id=agent_id,
        dataset_id=dataset_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [RunResponse.model_validate(r) for r in runs],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/projects/{project_id}/runs/{run_id}",
    response_model=RunResponse,
)
async def get_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    project, _ = context
    run = await EvaluationService.get_run(session, project.id, run_id)
    return RunResponse.model_validate(run)


@router.post(
    "/projects/{project_id}/runs/{run_id}/cancel",
    response_model=RunResponse,
)
async def cancel_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    project, _ = context
    run = await EvaluationService.cancel_run(
        session=session,
        project_id=project.id,
        run_id=run_id,
        actor=current_user,
    )
    return RunResponse.model_validate(run)


@router.post(
    "/projects/{project_id}/runs/{run_id}/resume",
    response_model=RunResponse,
)
async def resume_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    project, _ = context
    run = await EvaluationService.resume_run(
        session=session,
        project_id=project.id,
        run_id=run_id,
        actor=current_user,
    )
    return RunResponse.model_validate(run)


@router.post(
    "/projects/{project_id}/runs/{run_id}/rerun",
    response_model=RunResponse,
    status_code=status.HTTP_201_CREATED,
)
async def rerun_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(
        require_project_member(["owner", "editor"])
    ),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> RunResponse:
    project, _ = context
    new_run = await EvaluationService.rerun_run(
        session=session,
        project_id=project.id,
        run_id=run_id,
        actor=current_user,
    )
    return RunResponse.model_validate(new_run)


@router.get(
    "/projects/{project_id}/runs/{run_id}/results",
    response_model=Dict[str, Any],
)
async def list_run_results(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    task_kind: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    outcome: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    project, _ = context
    results, total = await EvaluationService.get_run_results(
        session=session,
        project_id=project.id,
        run_id=run_id,
        task_kind=task_kind,
        status=status,
        outcome=outcome,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [TaskResultResponse.model_validate(r) for r in results],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/projects/{project_id}/runs/{run_id}/results/{result_id}",
    response_model=TaskResultDetailResponse,
)
async def get_result_detail(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    result_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> TaskResultDetailResponse:
    project, _ = context
    tr = await EvaluationService.get_task_result_detail(session, project.id, run_id, result_id)
    resp = TaskResultDetailResponse.model_validate(tr)

    # Fetch spans from execution_traces if trace_id exists
    if tr.trace_id:
        spans_stmt = (
            sa.select(ExecutionTraceRecord)
            .where(ExecutionTraceRecord.trace_id == tr.trace_id)
            .order_by(ExecutionTraceRecord.start_time.asc())
        )
        res = await session.execute(spans_stmt)
        resp.spans = [
            {
                "span_id": s.span_id,
                "name": s.name,
                "duration_ms": s.duration_ms,
                "attributes": s.attributes,
            }
            for s in res.scalars().all()
        ]

    # Fetch tool calls if gateway_session_id exists
    if tr.gateway_session_id:
        calls_stmt = (
            sa.select(ToolCallRecord)
            .where(ToolCallRecord.session_id == tr.gateway_session_id)
            .order_by(ToolCallRecord.created_at.asc())
        )
        res = await session.execute(calls_stmt)
        resp.tool_calls = [
            {
                "tool_name": c.tool_name,
                "arguments": c.arguments,
                "status": c.status,
                "output": c.output,
                "denial_reason": c.denial_reason,
                "duration_ms": c.duration_ms,
            }
            for c in res.scalars().all()
        ]

    return resp


@router.get(
    "/projects/{project_id}/runs/{run_id}/results/{result_id}/trace",
    response_model=List[Dict[str, Any]],
)
async def get_result_trace(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    result_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    project, _ = context
    tr = await EvaluationService.get_task_result_detail(session, project.id, run_id, result_id)
    if not tr.trace_id:
        return []
    spans_stmt = (
        sa.select(ExecutionTraceRecord)
        .where(ExecutionTraceRecord.trace_id == tr.trace_id)
        .order_by(ExecutionTraceRecord.start_time.asc())
    )
    res = await session.execute(spans_stmt)
    return [
        {
            "span_id": s.span_id,
            "name": s.name,
            "duration_ms": s.duration_ms,
            "attributes": s.attributes,
        }
        for s in res.scalars().all()
    ]


@router.get(
    "/projects/{project_id}/runs/{run_id}/results/{result_id}/tool-calls",
    response_model=List[Dict[str, Any]],
)
async def get_result_tool_calls(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    result_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    project, _ = context
    tr = await EvaluationService.get_task_result_detail(session, project.id, run_id, result_id)
    if not tr.gateway_session_id:
        return []
    calls_stmt = (
        sa.select(ToolCallRecord)
        .where(ToolCallRecord.session_id == tr.gateway_session_id)
        .order_by(ToolCallRecord.created_at.asc())
    )
    res = await session.execute(calls_stmt)
    return [
        {
            "tool_name": c.tool_name,
            "arguments": c.arguments,
            "status": c.status,
            "output": c.output,
            "denial_reason": c.denial_reason,
            "duration_ms": c.duration_ms,
        }
        for c in res.scalars().all()
    ]


@router.get(
    "/projects/{project_id}/runs/{run_id}/metrics",
    response_model=Dict[str, Any],
)
async def get_run_metrics(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    project, _ = context
    return await EvaluationService.get_run_metrics(session, project.id, run_id)


@router.get("/projects/{project_id}/runs/{run_id}/report")
async def get_run_report(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    format: str = Query("json", description="Report format: json | markdown | html"),
    accept: Optional[str] = Header(None),
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Response:
    project, _ = context
    req_format = format.lower()
    if accept and "text/html" in accept and format == "json":
        req_format = "html"
    elif accept and "text/markdown" in accept and format == "json":
        req_format = "markdown"

    report_content = await EvaluationService.get_run_report(
        session=session,
        project_id=project.id,
        run_id=run_id,
        report_format=req_format,
    )

    if req_format in ("md", "markdown"):
        return PlainTextResponse(report_content, media_type="text/markdown")
    elif req_format == "html":
        return HTMLResponse(report_content)
    else:
        return Response(report_content, media_type="application/json")


@router.get("/projects/{project_id}/runs/{run_id}/report.json")
async def get_run_report_json(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Response:
    project, _ = context
    report_content = await EvaluationService.get_run_report(session, project.id, run_id, "json")
    return Response(report_content, media_type="application/json")


@router.get("/projects/{project_id}/runs/{run_id}/report.md")
async def get_run_report_md(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Response:
    project, _ = context
    report_content = await EvaluationService.get_run_report(session, project.id, run_id, "markdown")
    return PlainTextResponse(report_content, media_type="text/markdown")


@router.get("/projects/{project_id}/runs/{run_id}/report.html")
async def get_run_report_html(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> Response:
    project, _ = context
    report_content = await EvaluationService.get_run_report(session, project.id, run_id, "html")
    return HTMLResponse(report_content)


@router.get("/projects/{project_id}/runs/{run_id}/events")
async def stream_run_events(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    context: Tuple[Project, Optional[ProjectMember]] = Depends(require_project_member()),
    session: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Optional SSE stream reporting run progress and status events."""
    project, _ = context
    run = await EvaluationService.get_run(session, project.id, run_id)

    async def event_generator():
        # Emit initial state
        yield f"event: status\ndata: {{\"status\": \"{run.status}\"}}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
