from datetime import datetime, timezone
from typing import List, Optional
import uuid
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.gateway.models import (
    ExecutionTraceRecord,
    GatewaySession,
    SecurityEventRecord,
    ToolCallRecord,
)


class GatewaySessionRepository:
    @staticmethod
    async def create(
        session: AsyncSession, gateway_session: GatewaySession
    ) -> GatewaySession:
        session.add(gateway_session)
        await session.flush()
        return gateway_session

    @staticmethod
    async def get_by_id(
        session: AsyncSession, session_id: uuid.UUID
    ) -> Optional[GatewaySession]:
        stmt = select(GatewaySession).where(GatewaySession.id == session_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def list_for_project(
        session: AsyncSession, project_id: uuid.UUID
    ) -> List[GatewaySession]:
        stmt = (
            select(GatewaySession)
            .where(GatewaySession.project_id == project_id)
            .order_by(desc(GatewaySession.created_at))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def get_by_token_hash(
        session: AsyncSession, token_hash: str, for_update: bool = False
    ) -> Optional[GatewaySession]:
        stmt = select(GatewaySession).where(GatewaySession.session_token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_for_update(
        session: AsyncSession, session_id: uuid.UUID
    ) -> Optional[GatewaySession]:
        """Locks the session row with SELECT ... FOR UPDATE to eliminate concurrency races."""
        stmt = (
            select(GatewaySession)
            .where(GatewaySession.id == session_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def list_for_project(
        session: AsyncSession, project_id: uuid.UUID
    ) -> List[GatewaySession]:
        stmt = (
            select(GatewaySession)
            .where(GatewaySession.project_id == project_id)
            .order_by(desc(GatewaySession.created_at))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())


class ToolCallRepository:
    @staticmethod
    async def create(
        session: AsyncSession, record: ToolCallRecord
    ) -> ToolCallRecord:
        session.add(record)
        await session.flush()
        return record

    @staticmethod
    async def get_by_id(
        session: AsyncSession, call_id: uuid.UUID
    ) -> Optional[ToolCallRecord]:
        stmt = select(ToolCallRecord).where(ToolCallRecord.id == call_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_by_session_and_client_call_id(
        session: AsyncSession, session_id: uuid.UUID, client_call_id: str
    ) -> Optional[ToolCallRecord]:
        stmt = select(ToolCallRecord).where(
            ToolCallRecord.session_id == session_id,
            ToolCallRecord.client_call_id == client_call_id,
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def count_recent_calls(
        session: AsyncSession, session_id: uuid.UUID, since_time: datetime
    ) -> int:
        stmt = select(func.count(ToolCallRecord.id)).where(
            ToolCallRecord.session_id == session_id,
            ToolCallRecord.created_at >= since_time,
        )
        res = await session.execute(stmt)
        return res.scalar_one() or 0

    @staticmethod
    async def list_for_session(
        session: AsyncSession, session_id: uuid.UUID
    ) -> List[ToolCallRecord]:
        stmt = (
            select(ToolCallRecord)
            .where(ToolCallRecord.session_id == session_id)
            .order_by(desc(ToolCallRecord.created_at))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())


class SecurityEventRepository:
    @staticmethod
    async def create(
        session: AsyncSession, record: SecurityEventRecord
    ) -> SecurityEventRecord:
        session.add(record)
        await session.flush()
        return record

    @staticmethod
    async def list_for_session(
        session: AsyncSession, session_id: uuid.UUID
    ) -> List[SecurityEventRecord]:
        stmt = (
            select(SecurityEventRecord)
            .where(SecurityEventRecord.session_id == session_id)
            .order_by(desc(SecurityEventRecord.created_at))
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def list_for_project(
        session: AsyncSession,
        project_id: uuid.UUID,
        event_type: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 100,
    ) -> List[SecurityEventRecord]:
        stmt = (
            select(SecurityEventRecord)
            .where(SecurityEventRecord.project_id == project_id)
            .order_by(desc(SecurityEventRecord.created_at))
            .limit(limit)
        )
        if event_type:
            stmt = stmt.where(SecurityEventRecord.event_type == event_type)
        if severity:
            stmt = stmt.where(SecurityEventRecord.severity == severity)
        res = await session.execute(stmt)
        return list(res.scalars().all())


class ExecutionTraceRepository:
    @staticmethod
    async def create(
        session: AsyncSession, record: ExecutionTraceRecord
    ) -> ExecutionTraceRecord:
        session.add(record)
        await session.flush()
        return record
