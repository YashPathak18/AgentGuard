from datetime import datetime
from typing import Any, Dict, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    decision_reason: Optional[str] = None
    arguments: Optional[Dict[str, Any]] = None
    expected_arguments_hash: Optional[str] = None


class ApprovalRequestResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    tool_call_id: Optional[uuid.UUID]
    project_id: uuid.UUID
    policy_id: Optional[uuid.UUID]
    policy_rule_id: Optional[uuid.UUID]
    tool_name: str
    tool_version: Optional[int]
    arguments: Dict[str, Any]
    arguments_hash: str
    status: str
    expires_at: datetime
    decided_at: Optional[datetime]
    decided_by_user_id: Optional[uuid.UUID]
    decision_reason: Optional[str]
    execution_call_id: Optional[uuid.UUID]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
