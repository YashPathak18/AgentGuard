from typing import List, Optional
import uuid
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.approvals.models import ApprovalRequest


class ApprovalRepository:
    @staticmethod
    async def create(session: AsyncSession, approval: ApprovalRequest) -> ApprovalRequest:
        session.add(approval)
        await session.flush()
        return approval

    @staticmethod
    async def get_by_id(
        session: AsyncSession, approval_id: uuid.UUID
    ) -> Optional[ApprovalRequest]:
        stmt = select(ApprovalRequest).where(ApprovalRequest.id == approval_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def count_pending_for_session(
        session: AsyncSession, session_id: uuid.UUID
    ) -> int:
        stmt = (
            select(func.count(ApprovalRequest.id))
            .where(
                ApprovalRequest.session_id == session_id,
                ApprovalRequest.status == "pending",
            )
        )
        res = await session.execute(stmt)
        return res.scalar_one() or 0

    @staticmethod
    async def list_for_project(
        session: AsyncSession,
        project_id: uuid.UUID,
        status: Optional[str] = None,
        session_id: Optional[uuid.UUID] = None,
    ) -> List[ApprovalRequest]:
        stmt = (
            select(ApprovalRequest)
            .where(ApprovalRequest.project_id == project_id)
            .order_by(desc(ApprovalRequest.created_at))
        )
        if status:
            stmt = stmt.where(ApprovalRequest.status == status)
        if session_id:
            stmt = stmt.where(ApprovalRequest.session_id == session_id)

        res = await session.execute(stmt)
        return list(res.scalars().all())
