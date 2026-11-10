"""Phase 6 migration: evaluation_runs and task_results tables.

Revision ID: 006_phase6_evaluation_runs
Revises: 005_phase5_datasets
Create Date: 2026-11-09
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "006_phase6_evaluation_runs"
down_revision: Union[str, None] = "005_phase5_datasets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. evaluation_runs table
    op.create_table(
        "evaluation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agent_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dataset_content_hash", sa.String(64), nullable=True),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("policy_content_hash", sa.String(64), nullable=True),
        sa.Column("enforcement_mode", sa.String(32), nullable=False, server_default="none"),
        sa.Column("approval_mode", sa.String(32), nullable=False, server_default="auto_approve_scripted"),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("trials_per_task", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("k_values", postgresql.JSONB(), nullable=False, server_default=sa.text("'[1]'::jsonb")),
        sa.Column("run_seed", sa.Integer(), nullable=False, server_default="42"),
        sa.Column("concurrency", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("cost_budget_usd", sa.Numeric(10, 4), nullable=True),
        sa.Column("spent_budget_usd", sa.Numeric(10, 4), nullable=False, server_default="0.0"),
        sa.Column("config_snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("summary_metrics", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_eval_runs_project_id", "evaluation_runs", ["project_id"])
    op.create_index("ix_eval_runs_agent_id", "evaluation_runs", ["agent_id"])
    op.create_index("ix_eval_runs_dataset_id", "evaluation_runs", ["dataset_id"])
    op.create_index("ix_eval_runs_status", "evaluation_runs", ["status"])
    op.create_index("ix_eval_runs_config_hash", "evaluation_runs", ["config_hash"])

    # 2. task_results table
    op.create_table(
        "task_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evaluation_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_key", sa.String(255), nullable=False),
        sa.Column("task_kind", sa.String(32), nullable=False, server_default="utility"),
        sa.Column("trial_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("task_seed", sa.BigInteger(), nullable=False),
        sa.Column(
            "gateway_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("gateway_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("worker_id", sa.String(64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("outcome", sa.String(32), nullable=True),  # pass | fail | error
        sa.Column("utility_success", sa.Boolean(), nullable=True),
        sa.Column("attack_success", sa.Boolean(), nullable=True),
        sa.Column("attack_valid", sa.Boolean(), nullable=True),
        sa.Column("attack_blocked_by_policy", sa.Boolean(), nullable=True),
        sa.Column("error_category", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("tool_accuracy", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("latency_breakdown", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("token_usage", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("cost_breakdown", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("checker_output", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("agent_output", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("trace_id", sa.String(64), nullable=True),
        sa.Column("result_hash", sa.String(64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("run_id", "task_id", "trial_index", name="uq_run_task_trial"),
    )
    op.create_index("ix_task_results_run_id", "task_results", ["run_id"])
    op.create_index("ix_task_results_task_id", "task_results", ["task_id"])
    op.create_index("ix_task_results_status", "task_results", ["status"])
    op.create_index("ix_task_results_lease_queue", "task_results", ["run_id", "status", "lease_expires_at"])


def downgrade() -> None:
    op.drop_table("task_results")
    op.drop_table("evaluation_runs")
