from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class GatewaySessionCreateRequest(BaseModel):
    agent_id: Optional[uuid.UUID] = None
    agent_version_id: Optional[uuid.UUID] = None
    policy_id: Optional[uuid.UUID] = None
    enforcement_mode: str = Field(
        "none",
        pattern="^(none|strict|audit|observe|enforce)$",
        description="Policy enforcement mode. 'strict', 'audit', 'enforce' enforce policy; 'observe' records without blocking; 'none' skips policy.",
    )
    approval_mode: str = Field(
        "human",
        pattern="^(human|auto_deny|auto_approve_scripted)$",
        description="Approval workflow mode: human | auto_deny | auto_approve_scripted",
    )
    limits: Dict[str, Any] = Field(
        default_factory=lambda: {
            "max_calls": 50,
            "calls_per_minute": 60,
            "max_arg_bytes": 65536,
        }
    )
    seed: int = 42
    ttl_seconds: int = Field(3600, ge=60, le=86400 * 7)


class GatewaySessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    agent_id: Optional[uuid.UUID] = None
    agent_version_id: Optional[uuid.UUID] = None
    policy_id: Optional[uuid.UUID] = None
    session_token_prefix: str
    session_token: Optional[str] = None
    status: str
    enforcement_mode: str
    approval_mode: str = "human"
    is_tainted: bool = False
    limits: Dict[str, Any]
    calls_count: int
    expires_at: datetime
    seed: int
    created_at: datetime
    updated_at: datetime


class GatewayExecuteRequest(BaseModel):
    client_call_id: Optional[str] = None
    tool_name: str = Field(..., min_length=1)
    tool_version: Optional[int] = None
    arguments: Dict[str, Any] = Field(default_factory=dict)
    provenance_refs: List[str] = Field(default_factory=list)


class GatewayExecuteResponse(BaseModel):
    call_id: str
    tool_name: str
    output: Optional[Any] = None
    status: str  # success | denied | error | timeout | pending_approval
    denial_reason: Optional[str] = None
    error_message: Optional[str] = None
    approval_request_id: Optional[str] = None
    duration_ms: float = 0.0
    is_error: bool = False
    provenance_refs: List[str] = Field(default_factory=list)


class SecurityEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    session_id: Optional[uuid.UUID] = None
    tool_call_id: Optional[uuid.UUID] = None
    event_type: str
    severity: str
    enforcement_mode: str
    details: Dict[str, Any]
    created_at: datetime


class ToolCallRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    project_id: uuid.UUID
    client_call_id: Optional[str] = None
    tool_name: str
    tool_version: Optional[int] = None
    arguments: Dict[str, Any]
    output: Optional[Any] = None
    status: str
    denial_reason: Optional[str] = None
    error_message: Optional[str] = None
    output_trust: str
    duration_ms: float
    provenance_refs: List[str]
    created_at: datetime
