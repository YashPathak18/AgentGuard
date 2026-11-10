from datetime import datetime
from typing import Any, Dict, Optional
import uuid
from pydantic import BaseModel, ConfigDict


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sequence_number: int
    timestamp: datetime
    actor_type: str
    actor_id: str
    action: str
    target_type: str
    target_id: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    payload: Dict[str, Any]
    prev_hash: str
    event_hash: str


class AuditVerifyResponse(BaseModel):
    verified: bool
    total_events: int
    head_hash: Optional[str] = None
    corrupted_at_sequence: Optional[int] = None
    reason: Optional[str] = None
