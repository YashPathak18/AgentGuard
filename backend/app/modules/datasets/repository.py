"""Database repository for evaluation datasets and tasks."""

from typing import List, Optional
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.modules.datasets.models import EvaluationDataset, EvaluationTask


class DatasetRepository:
    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        include_tasks: bool = False,
    ) -> Optional[EvaluationDataset]:
        stmt = select(EvaluationDataset).where(
            EvaluationDataset.project_id == project_id,
            EvaluationDataset.id == dataset_id,
        )
        if include_tasks:
            stmt = stmt.options(selectinload(EvaluationDataset.tasks))
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_slug_and_version(
        session: AsyncSession,
        project_id: uuid.UUID,
        slug: str,
        version: int,
    ) -> Optional[EvaluationDataset]:
        stmt = select(EvaluationDataset).where(
            EvaluationDataset.project_id == project_id,
            EvaluationDataset.slug == slug,
            EvaluationDataset.version == version,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_next_version(
        session: AsyncSession,
        project_id: uuid.UUID,
        slug: str,
    ) -> int:
        stmt = select(func.max(EvaluationDataset.version)).where(
            EvaluationDataset.project_id == project_id,
            EvaluationDataset.slug == slug,
        )
        res = await session.execute(stmt)
        max_ver = res.scalar()
        return (max_ver or 0) + 1

    @staticmethod
    async def list_for_project(
        session: AsyncSession,
        project_id: uuid.UUID,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> List[EvaluationDataset]:
        stmt = (
            select(EvaluationDataset)
            .where(EvaluationDataset.project_id == project_id)
            .order_by(EvaluationDataset.created_at.desc())
            .limit(limit)
        )
        if status:
            stmt = stmt.where(EvaluationDataset.status == status)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def create(
        session: AsyncSession,
        dataset: EvaluationDataset,
    ) -> EvaluationDataset:
        session.add(dataset)
        await session.flush()
        return dataset

    @staticmethod
    async def delete(
        session: AsyncSession,
        dataset: EvaluationDataset,
    ) -> None:
        await session.delete(dataset)
        await session.flush()

    @staticmethod
    async def get_task_count(
        session: AsyncSession,
        dataset_id: uuid.UUID,
    ) -> int:
        stmt = select(func.count(EvaluationTask.id)).where(
            EvaluationTask.dataset_id == dataset_id
        )
        res = await session.execute(stmt)
        return res.scalar() or 0

    @staticmethod
    async def list_tasks(
        session: AsyncSession,
        dataset_id: uuid.UUID,
    ) -> List[EvaluationTask]:
        stmt = (
            select(EvaluationTask)
            .where(EvaluationTask.dataset_id == dataset_id)
            .order_by(EvaluationTask.task_index.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_task_by_id(
        session: AsyncSession,
        dataset_id: uuid.UUID,
        task_id: uuid.UUID,
    ) -> Optional[EvaluationTask]:
        stmt = select(EvaluationTask).where(
            EvaluationTask.dataset_id == dataset_id,
            EvaluationTask.id == task_id,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_task_by_key(
        session: AsyncSession,
        dataset_id: uuid.UUID,
        task_key: str,
    ) -> Optional[EvaluationTask]:
        stmt = select(EvaluationTask).where(
            EvaluationTask.dataset_id == dataset_id,
            EvaluationTask.task_key == task_key,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_next_task_index(
        session: AsyncSession,
        dataset_id: uuid.UUID,
    ) -> int:
        stmt = select(func.max(EvaluationTask.task_index)).where(
            EvaluationTask.dataset_id == dataset_id
        )
        res = await session.execute(stmt)
        max_idx = res.scalar()
        return 0 if max_idx is None else max_idx + 1

    @staticmethod
    async def create_task(
        session: AsyncSession,
        task: EvaluationTask,
    ) -> EvaluationTask:
        session.add(task)
        await session.flush()
        return task

    @staticmethod
    async def delete_task(
        session: AsyncSession,
        task: EvaluationTask,
    ) -> None:
        await session.delete(task)
        await session.flush()
