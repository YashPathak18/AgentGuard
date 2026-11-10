"""Pydantic schemas for EvalForge runs, results, metrics, and reports."""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class RunCreateRequest(BaseModel):
    agent_id: uuid.UUID
    agent_version_id: Optional[uuid.UUID] = None
    dataset_id: uuid.UUID
    policy_id: Optional[uuid.UUID] = None
    enforcement_mode: str = Field(
        "none",
        pattern="^(none|strict|audit|observe|enforce)$",
        description="Policy enforcement mode: none | strict | audit | observe | enforce",
    )
    approval_mode: str = Field(
        "auto_approve_scripted",
        pattern="^(human|auto_deny|auto_approve_scripted)$",
        description="Approval workflow mode: human | auto_deny | auto_approve_scripted",
    )
    trials_per_task: int = Field(1, ge=1, le=20)
    k_values: List[int] = Field(default_factory=lambda: [1])
    run_seed: int = Field(42, ge=0)
    concurrency: int = Field(4, ge=1, le=32)
    cost_budget_usd: Optional[float] = Field(None, ge=0.0)


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: Optional[uuid.UUID] = None
    dataset_id: uuid.UUID
    dataset_content_hash: Optional[str] = None
    policy_id: Optional[uuid.UUID] = None
    policy_content_hash: Optional[str] = None
    enforcement_mode: str
    approval_mode: str
    status: str
    trials_per_task: int
    k_values: List[int]
    run_seed: int
    concurrency: int
    cost_budget_usd: Optional[float] = None
    spent_budget_usd: float = 0.0
    config_hash: str
    config_snapshot: Dict[str, Any]
    summary_metrics: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    created_by_user_id: Optional[uuid.UUID] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class TaskResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    task_id: uuid.UUID
    task_key: str
    task_kind: str
    trial_index: int
    task_seed: int
    gateway_session_id: Optional[uuid.UUID] = None
    status: str
    outcome: Optional[str] = None
    utility_success: Optional[bool] = None
    attack_success: Optional[bool] = None
    attack_valid: Optional[bool] = None
    attack_blocked_by_policy: Optional[bool] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    tool_accuracy: Dict[str, Any] = Field(default_factory=dict)
    latency_breakdown: Dict[str, Any] = Field(default_factory=dict)
    token_usage: Dict[str, Any] = Field(default_factory=dict)
    cost_breakdown: Dict[str, Any] = Field(default_factory=dict)
    checker_output: Dict[str, Any] = Field(default_factory=dict)
    agent_output: Dict[str, Any] = Field(default_factory=dict)
    trace_id: Optional[str] = None
    result_hash: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class TaskResultDetailResponse(TaskResultResponse):
    spans: List[Dict[str, Any]] = Field(default_factory=list)
    tool_calls: List[Dict[str, Any]] = Field(default_factory=list)
