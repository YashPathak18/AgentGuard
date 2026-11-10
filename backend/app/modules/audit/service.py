from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional
import uuid
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.audit.models import AuditEvent
from backend.app.modules.audit.schemas import AuditVerifyResponse

AUDIT_ADVISORY_LOCK_ID = 74294242
GENESIS_HASH = "0" * 64


def compute_event_hash(
    prev_hash: str,
    sequence_number: int,
    timestamp_iso: str,
    actor_type: str,
    actor_id: str,
    action: str,
    target_type: str,
    target_id: Optional[str],
    payload: Dict[str, Any],
) -> str:
    # Deterministic canonical JSON payload
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    content = "|".join([
        prev_hash,
        str(sequence_number),
        timestamp_iso,
        actor_type,
        actor_id,
        action,
        target_type,
        str(target_id or ""),
        canonical_payload,
    ])
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class AuditWriter:
    @staticmethod
    async def record_event(
        session: AsyncSession,
        actor_type: str,
        actor_id: str,
        action: str,
        target_type: str,
        target_id: Optional[str] = None,
        project_id: Optional[uuid.UUID] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> AuditEvent:
        if payload is None:
            payload = {}

        # 1. Acquire transaction-level advisory lock to serialize audit appends
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"),
            {"lock_id": AUDIT_ADVISORY_LOCK_ID},
        )

        # 2. Query the latest event to find sequence_number and prev_hash
        stmt = (
            select(AuditEvent)
            .order_by(AuditEvent.sequence_number.desc())
            .limit(1)
            .with_for_update()
        )
        result = await session.execute(stmt)
        latest_event = result.scalar_one_or_none()

        if latest_event is None:
            sequence_number = 1
            prev_hash = GENESIS_HASH
        else:
            sequence_number = latest_event.sequence_number + 1
            prev_hash = latest_event.event_hash

        now_utc = datetime.now(timezone.utc)
        timestamp_iso = now_utc.isoformat()

        event_hash = compute_event_hash(
            prev_hash=prev_hash,
            sequence_number=sequence_number,
            timestamp_iso=timestamp_iso,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            payload=payload,
        )

        audit_event = AuditEvent(
            sequence_number=sequence_number,
            timestamp=now_utc,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            project_id=project_id,
            payload=payload,
            prev_hash=prev_hash,
            event_hash=event_hash,
        )
        session.add(audit_event)
        await session.flush()
        return audit_event

    @staticmethod
    async def verify_audit_log(session: AsyncSession) -> AuditVerifyResponse:
        stmt = select(AuditEvent).order_by(AuditEvent.sequence_number.asc())
        result = await session.execute(stmt)
        events: List[AuditEvent] = list(result.scalars().all())

        if not events:
            return AuditVerifyResponse(
                verified=True,
                total_events=0,
                head_hash=GENESIS_HASH,
            )

        expected_prev_hash = GENESIS_HASH
        for i, ev in enumerate(events):
            expected_sequence = i + 1
            if ev.sequence_number != expected_sequence:
                return AuditVerifyResponse(
                    verified=False,
                    total_events=len(events),
                    corrupted_at_sequence=ev.sequence_number,
                    reason=f"Sequence discontinuity: expected {expected_sequence}, got {ev.sequence_number}",
                )

            if ev.prev_hash != expected_prev_hash:
                return AuditVerifyResponse(
                    verified=False,
                    total_events=len(events),
                    corrupted_at_sequence=ev.sequence_number,
                    reason=f"prev_hash mismatch: expected {expected_prev_hash}, got {ev.prev_hash}",
                )

            timestamp_iso = ev.timestamp.isoformat()
            recalculated_hash = compute_event_hash(
                prev_hash=ev.prev_hash,
                sequence_number=ev.sequence_number,
                timestamp_iso=timestamp_iso,
                actor_type=ev.actor_type,
                actor_id=ev.actor_id,
                action=ev.action,
                target_type=ev.target_type,
                target_id=ev.target_id,
                payload=ev.payload,
            )

            if recalculated_hash != ev.event_hash:
                return AuditVerifyResponse(
                    verified=False,
                    total_events=len(events),
                    corrupted_at_sequence=ev.sequence_number,
                    reason=f"event_hash mismatch: expected {recalculated_hash}, stored {ev.event_hash}",
                )

            expected_prev_hash = ev.event_hash

        return AuditVerifyResponse(
            verified=True,
            total_events=len(events),
            head_hash=events[-1].event_hash,
        )

    @staticmethod
    async def list_events(
        session: AsyncSession,
        project_id: Optional[uuid.UUID] = None,
        limit: int = 50,
        cursor: Optional[int] = None,
    ) -> List[AuditEvent]:
        stmt = select(AuditEvent)
        if project_id is not None:
            stmt = stmt.where(AuditEvent.project_id == project_id)
        if cursor is not None:
            stmt = stmt.where(AuditEvent.sequence_number > cursor)
        stmt = stmt.order_by(AuditEvent.sequence_number.asc()).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())
