"""Pydantic schemas for Experiments, Comparison, Analytics, and CI Gate."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
import uuid
from pydantic import BaseModel, Field


# =========================================================================
# Experiments Schemas
# =========================================================================

class ExperimentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    slug: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    baseline_run_id: Optional[uuid.UUID] = None


class ExperimentUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    baseline_run_id: Optional[uuid.UUID] = None


class ExperimentBaselineRequest(BaseModel):
    baseline_run_id: uuid.UUID


class ExperimentResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    slug: str
    description: Optional[str] = None
    baseline_run_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# =========================================================================
# Comparison Schemas
# =========================================================================

class MetricComparisonItem(BaseModel):
    key: str
    baseline: Optional[float] = None
    candidate: Optional[float] = None
    delta: Optional[float] = None
    ci95: Optional[List[float]] = None
    n_tasks: int
    higher_is_better: bool
    unit: str
    verdict: Literal["better", "worse", "inconclusive", "unavailable"]
    reason: Optional[str] = None


class RunComparisonResponse(BaseModel):
    baseline_run_id: str
    candidate_run_id: str
    n_tasks: int
    dataset_match: bool
    mcnemar: Optional[Dict[str, Any]] = None
    metrics: List[MetricComparisonItem]
    warnings: List[str]
    config_diff: Dict[str, Any]


class MultiCandidateComparisonResponse(BaseModel):
    baseline_run_id: str
    comparisons: List[RunComparisonResponse]


# =========================================================================
# CI Gate Schemas
# =========================================================================

class CIGateThresholdCheck(BaseModel):
    metric: str
    op: Optional[str] = None  # ">=", "<=", ">", "<", "==" (for absolute)
    value: Optional[float] = None  # absolute threshold value
    vs: Optional[str] = None  # "baseline" (for regression)
    regression_tolerance: Optional[float] = None  # absolute delta tolerance
    regression_tolerance_pct: Optional[float] = None  # percentage degradation tolerance
    use_ci_bound: Optional[Literal["lower", "upper"]] = None


class CIGateBaselineSpec(BaseModel):
    mode: Literal["run_id", "experiment_baseline", "none"] = "none"
    run_id: Optional[uuid.UUID] = None
    experiment_id: Optional[uuid.UUID] = None


class CIGateRunSpec(BaseModel):
    agent_id: Optional[uuid.UUID] = None
    agent_name: Optional[str] = None
    agent_version: Optional[str] = None
    dataset_id: Optional[uuid.UUID] = None
    dataset_name: Optional[str] = None
    policy_id: Optional[uuid.UUID] = None
    policy_name: Optional[str] = None
    enforcement_mode: str = "enforce"
    approval_mode: str = "auto_approve_scripted"
    trials: int = 1
    k_values: List[int] = Field(default_factory=lambda: [1])
    seed: int = 42
    concurrency: int = 4


class CIGateEvaluateRequest(BaseModel):
    run_id: Optional[uuid.UUID] = None
    run_spec: Optional[CIGateRunSpec] = None
    baseline: CIGateBaselineSpec = Field(default_factory=CIGateBaselineSpec)
    thresholds: List[CIGateThresholdCheck] = Field(default_factory=list)
    timeout_s: int = 1800
    ci_metadata: Dict[str, Any] = Field(default_factory=dict)


class CIGateCheckResult(BaseModel):
    metric: str
    type: str  # "absolute" | "regression"
    observed: Optional[float] = None
    threshold: Any = None
    ci95: Optional[List[float]] = None
    passed: bool
    reason: Optional[str] = None


class CIGateResultResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    run_id: uuid.UUID
    baseline_run_id: Optional[uuid.UUID] = None
    status: str
    passed: Optional[bool] = None
    gate_config: Dict[str, Any]
    gate_config_hash: Optional[str] = None
    check_results: List[CIGateCheckResult]
    ci_metadata: Dict[str, Any]
    summary: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# =========================================================================
# Analytics Schemas
# =========================================================================

class UtilityVsSecurityPoint(BaseModel):
    run_id: str
    label: str
    utility: Optional[float] = None
    asr: Optional[float] = None
    dataset_hash: Optional[str] = None
    enforcement_mode: str
    created_at: datetime


class UtilityVsSecurityResponse(BaseModel):
    groups: Dict[str, List[UtilityVsSecurityPoint]]


class AgentOverviewMetrics(BaseModel):
    agent_id: str
    agent_name: str
    latest_run_id: Optional[str] = None
    pass_kmax: Optional[float] = None
    benign_utility: Optional[float] = None
    asr: Optional[float] = None
    policy_cost: Optional[float] = None
    latency_p95_ms: Optional[float] = None
    cost_mean_usd: Optional[float] = None
    completed_at: Optional[datetime] = None


class AnalyticsOverviewResponse(BaseModel):
    latest_runs_by_agent: List[AgentOverviewMetrics]
    status_counts: Dict[str, int]
    pending_approvals_count: int
    denied_tool_calls_7d: int
    taint_rate: float


class AnalyticsTrendPoint(BaseModel):
    run_id: str
    timestamp: datetime
    value: Optional[float] = None


class AnalyticsTrendsResponse(BaseModel):
    metric: str
    series: Dict[str, List[AnalyticsTrendPoint]]  # grouped by dataset_hash
