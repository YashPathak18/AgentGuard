"""Phase 7 migration: experiments, ci_gate_results tables; add experiment_id FK to evaluation_runs.

Revision ID: 007_phase7_experiments
Revises: 006_phase6_evaluation_runs
Create Date: 2026-11-09
"""
from typing import Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers, used by Alembic.
revision: str = "007_phase7_experiments"
down_revision: Union[str, None] = "006_phase6_evaluation_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- experiments table ---
    op.create_table(
        "experiments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("baseline_run_id", UUID(as_uuid=True), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("project_id", "slug", name="uq_experiments_project_slug"),
    )

    # --- ci_gate_results table ---
    op.create_table(
        "ci_gate_results",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("baseline_run_id", UUID(as_uuid=True), sa.ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("idempotency_key", sa.String(255), nullable=True),
        sa.Column("idempotency_body_hash", sa.String(64), nullable=True),
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("passed", sa.Boolean, nullable=True),
        sa.Column("gate_config", JSONB, nullable=False, server_default="{}"),
        sa.Column("gate_config_hash", sa.String(64), nullable=True),
        sa.Column("check_results", JSONB, nullable=False, server_default="[]"),
        sa.Column("ci_metadata", JSONB, nullable=False, server_default="{}"),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("created_by_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_ci_gate_idempotency"),
    )

    # --- Add experiment_id FK to evaluation_runs ---
    op.add_column(
        "evaluation_runs",
        sa.Column("experiment_id", UUID(as_uuid=True), sa.ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_evaluation_runs_experiment_id", "evaluation_runs", ["experiment_id"])

    # --- Add triggered_by to evaluation_runs ---
    op.add_column(
        "evaluation_runs",
        sa.Column("triggered_by", sa.String(64), nullable=True, server_default="manual"),
    )


def downgrade() -> None:
    op.drop_index("ix_evaluation_runs_experiment_id", table_name="evaluation_runs")
    op.drop_column("evaluation_runs", "experiment_id")
    op.drop_column("evaluation_runs", "triggered_by")
    op.drop_table("ci_gate_results")
    op.drop_table("experiments")
