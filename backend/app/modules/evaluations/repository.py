"""Repository for evaluation runs and task results with PostgreSQL SKIP LOCKED queue."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import uuid
import sqlalchemy as sa
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.evaluations.models import EvaluationRun, TaskResult


class EvaluationRepository:

    @staticmethod
    async def create_run(session: AsyncSession, run: EvaluationRun) -> EvaluationRun:
        session.add(run)
        await session.flush()
        return run

    @staticmethod
    async def get_run_by_id(session: AsyncSession, run_id: uuid.UUID) -> Optional[EvaluationRun]:
        stmt = select(EvaluationRun).where(EvaluationRun.id == run_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def list_runs(
        session: AsyncSession,
        project_id: uuid.UUID,
        agent_id: Optional[uuid.UUID] = None,
        dataset_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[EvaluationRun], int]:
        conditions = [EvaluationRun.project_id == project_id]
        if agent_id:
            conditions.append(EvaluationRun.agent_id == agent_id)
        if dataset_id:
            conditions.append(EvaluationRun.dataset_id == dataset_id)
        if status:
            conditions.append(EvaluationRun.status == status)

        count_stmt = select(func.count(EvaluationRun.id)).where(*conditions)
        total_res = await session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(EvaluationRun)
            .where(*conditions)
            .order_by(EvaluationRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await session.execute(stmt)
        return list(res.scalars().all()), total

    @staticmethod
    async def create_task_results_batch(
        session: AsyncSession,
        results: List[TaskResult],
    ) -> None:
        session.add_all(results)
        await session.flush()

    @staticmethod
    async def list_task_results(
        session: AsyncSession,
        run_id: uuid.UUID,
        task_kind: Optional[str] = None,
        status: Optional[str] = None,
        outcome: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[TaskResult], int]:
        conditions = [TaskResult.run_id == run_id]
        if task_kind:
            conditions.append(TaskResult.task_kind == task_kind)
        if status:
            conditions.append(TaskResult.status == status)
        if outcome:
            conditions.append(TaskResult.outcome == outcome)

        count_stmt = select(func.count(TaskResult.id)).where(*conditions)
        total_res = await session.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(TaskResult)
            .where(*conditions)
            .order_by(TaskResult.trial_index.asc(), TaskResult.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        res = await session.execute(stmt)
        return list(res.scalars().all()), total

    @staticmethod
    async def get_all_results_for_run(
        session: AsyncSession,
        run_id: uuid.UUID,
    ) -> List[TaskResult]:
        stmt = (
            select(TaskResult)
            .where(TaskResult.run_id == run_id)
            .order_by(TaskResult.trial_index.asc(), TaskResult.created_at.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_task_result_by_id(
        session: AsyncSession,
        result_id: uuid.UUID,
    ) -> Optional[TaskResult]:
        stmt = select(TaskResult).where(TaskResult.id == result_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def claim_next_task_result(
        session: AsyncSession,
        run_id: uuid.UUID,
        worker_id: str,
        lease_seconds: int = 120,
    ) -> Optional[TaskResult]:
        """Claims next pending or stale-lease task_result using FOR UPDATE SKIP LOCKED."""
        now = datetime.now(timezone.utc)
        stmt = (
            select(TaskResult)
            .where(
                TaskResult.run_id == run_id,
                sa.or_(
                    TaskResult.status == "pending",
                    sa.and_(
                        TaskResult.status == "claimed",
                        TaskResult.lease_expires_at < now,
                    ),
                ),
            )
            .order_by(TaskResult.trial_index.asc(), TaskResult.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        res = await session.execute(stmt)
        row = res.scalar_one_or_none()

        if row:
            row.status = "claimed"
            row.worker_id = worker_id
            row.lease_expires_at = now + timedelta(seconds=lease_seconds)
            if not row.started_at:
                row.started_at = now
            await session.flush()

        return row

    @staticmethod
    async def requeue_stale_leases(
        session: AsyncSession,
        run_id: uuid.UUID,
    ) -> int:
        """Recovers crashed/stale workers by marking timed-out claimed results as interrupted."""
        now = datetime.now(timezone.utc)
        stmt = (
            update(TaskResult)
            .where(
                TaskResult.run_id == run_id,
                TaskResult.status == "claimed",
                TaskResult.lease_expires_at < now,
            )
            .values(
                status="interrupted",
                error_category="interrupted",
                error_message="Worker lease expired without completion (crash recovery)",
            )
        )
        res = await session.execute(stmt)
        return res.rowcount

    @staticmethod
    async def reset_interrupted_for_resume(
        session: AsyncSession,
        run_id: uuid.UUID,
    ) -> int:
        """Resets cancelled or interrupted unfinished results back to pending on resume."""
        stmt = (
            update(TaskResult)
            .where(
                TaskResult.run_id == run_id,
                TaskResult.status.in_(["cancelled", "interrupted", "claimed"]),
                TaskResult.outcome.is_(None),
            )
            .values(
                status="pending",
                worker_id=None,
                lease_expires_at=None,
                error_category=None,
                error_message=None,
            )
        )
        res = await session.execute(stmt)
        return res.rowcount

    @staticmethod
    async def cancel_pending_results(
        session: AsyncSession,
        run_id: uuid.UUID,
    ) -> int:
        stmt = (
            update(TaskResult)
            .where(
                TaskResult.run_id == run_id,
                TaskResult.status.in_(["pending", "claimed"]),
            )
            .values(
                status="cancelled",
                error_category="cancelled",
                error_message="Evaluation run cancelled by operator",
            )
        )
        res = await session.execute(stmt)
        return res.rowcount
