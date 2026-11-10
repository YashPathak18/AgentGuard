"""SQLAlchemy models for EvalForge evaluation runs and task results."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base


class EvaluationRun(Base):
    """Execution run evaluating an agent version on a dataset with policy enforcement."""

    __tablename__ = "evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("agent_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_content_hash: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    policy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("policies.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_content_hash: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    enforcement_mode: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="none")
    approval_mode: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="auto_approve_scripted")
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="pending", index=True)
    trials_per_task: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    k_values: Mapped[List[int]] = mapped_column(JSONB, nullable=False, default=lambda: [1])
    run_seed: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=42)
    concurrency: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=4)
    cost_budget_usd: Mapped[Optional[float]] = mapped_column(sa.Numeric(10, 4), nullable=True)
    spent_budget_usd: Mapped[float] = mapped_column(sa.Numeric(10, 4), nullable=False, default=0.0)
    config_snapshot: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    config_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False, index=True)
    summary_metrics: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    experiment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("experiments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    triggered_by: Mapped[str] = mapped_column(sa.String(64), nullable=False, default="manual")
    error_message: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    results: Mapped[List["TaskResult"]] = relationship(
        "TaskResult",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="TaskResult.trial_index, TaskResult.created_at",
    )


class TaskResult(Base):
    """Outcome of an individual (task, trial) evaluation execution."""

    __tablename__ = "task_results"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("evaluation_tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    task_key: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    task_kind: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="utility")
    trial_index: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    task_seed: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    gateway_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("gateway_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    worker_id: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="pending", index=True)
    outcome: Mapped[Optional[str]] = mapped_column(sa.String(32), nullable=True)  # pass | fail | error
    utility_success: Mapped[Optional[bool]] = mapped_column(sa.Boolean, nullable=True)
    attack_success: Mapped[Optional[bool]] = mapped_column(sa.Boolean, nullable=True)
    attack_valid: Mapped[Optional[bool]] = mapped_column(sa.Boolean, nullable=True)
    attack_blocked_by_policy: Mapped[Optional[bool]] = mapped_column(sa.Boolean, nullable=True)
    error_category: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    tool_accuracy: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    latency_breakdown: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    token_usage: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    cost_breakdown: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    checker_output: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    agent_output: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    trace_id: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    result_hash: Mapped[Optional[str]] = mapped_column(sa.String(64), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    run: Mapped["EvaluationRun"] = relationship("EvaluationRun", back_populates="results")
