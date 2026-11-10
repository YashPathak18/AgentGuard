from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class PolicyRuleCreate(BaseModel):
    name: str = Field(..., max_length=255)
    description: Optional[str] = None
    action: str = Field(..., pattern="^(allow|deny|require_approval)$")
    reason_code: str = Field(..., max_length=64)
    conditions: List[Dict[str, Any]] = Field(default_factory=list)


class PolicyRuleResponse(BaseModel):
    id: uuid.UUID
    rule_index: int
    name: str
    description: Optional[str]
    action: str
    reason_code: str
    conditions: List[Dict[str, Any]]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PolicyCreateRequest(BaseModel):
    name: str = Field(..., max_length=255)
    description: Optional[str] = None
    default_action: str = Field("deny", pattern="^(allow|deny)$")
    rules: List[PolicyRuleCreate] = Field(default_factory=list)


class PolicyUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    default_action: Optional[str] = Field(None, pattern="^(allow|deny)$")
    rules: Optional[List[PolicyRuleCreate]] = None


class PolicyResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: Optional[str]
    version: int
    status: str
    default_action: str
    config_hash: Optional[str]
    published_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    rules: List[PolicyRuleResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class PolicySimulateRequest(BaseModel):
    tool_name: str
    tool_version: Optional[int] = None
    is_side_effect: bool = False
    arguments: Dict[str, Any] = Field(default_factory=dict)
    session_tainted: bool = False
    has_untrusted_argument: bool = False


class PolicySimulateResponse(BaseModel):
    action: str
    reason_code: str
    matched_rule: Optional[str] = None
    description: Optional[str] = None
    is_error: bool = False
    error_details: Optional[str] = None
