from typing import List, Optional
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_db
from backend.app.modules.audit.schemas import AuditEventResponse, AuditVerifyResponse
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.identity.dependencies import get_current_user
from backend.app.modules.identity.models import User

router = APIRouter(tags=["audit"])


@router.get("/audit-events", response_model=List[AuditEventResponse])
async def list_audit_events(
    project_id: Optional[uuid.UUID] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    cursor: Optional[int] = Query(None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> List[AuditEventResponse]:
    events = await AuditWriter.list_events(
        session=session,
        project_id=project_id,
        limit=limit,
        cursor=cursor,
    )
    return [AuditEventResponse.model_validate(e) for e in events]


@router.get("/audit/verify", response_model=AuditVerifyResponse)
async def verify_audit_events(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AuditVerifyResponse:
    return await AuditWriter.verify_audit_log(session)
