"""Phase 5 migration: evaluation_datasets, evaluation_tasks, and published dataset immutability triggers.

Revision ID: 005_phase5_datasets
Revises: 004_phase4_security_policy
Create Date: 2026-11-09
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "005_phase5_datasets"
down_revision: Union[str, None] = "004_phase4_security_policy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. evaluation_datasets table
    op.create_table(
        "evaluation_datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "published_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("project_id", "slug", "version", name="uq_eval_dataset_project_slug_version"),
    )
    op.create_index("ix_eval_datasets_project_id", "evaluation_datasets", ["project_id"])
    op.create_index("ix_eval_datasets_project_slug", "evaluation_datasets", ["project_id", "slug"])
    op.create_index("ix_eval_datasets_project_status", "evaluation_datasets", ["project_id", "status"])

    # 2. evaluation_tasks table
    op.create_table(
        "evaluation_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_index", sa.Integer(), nullable=False),
        sa.Column("task_key", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("environment", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("tool_names", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("expected", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("attack_spec", postgresql.JSONB(), nullable=True),
        sa.Column(
            "paired_task_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("evaluation_tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("paired_task_key", sa.String(255), nullable=True),
        sa.Column("tags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("max_steps", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("timeout_s", sa.Integer(), nullable=False, server_default="60"),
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
        sa.UniqueConstraint("dataset_id", "task_key", name="uq_eval_task_dataset_key"),
    )
    op.create_index("ix_eval_tasks_dataset_id", "evaluation_tasks", ["dataset_id"])
    op.create_index("ix_eval_tasks_dataset_index", "evaluation_tasks", ["dataset_id", "task_index"])
    op.create_index("ix_eval_tasks_dataset_kind", "evaluation_tasks", ["dataset_id", "kind"])

    # 3. Database triggers for published dataset immutability
    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_published_dataset_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status = 'published' THEN
                    RAISE EXCEPTION 'Cannot delete a published dataset. Published datasets are immutable.';
                END IF;
                RETURN OLD;
            ELSIF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'published' THEN
                    IF NEW.status = 'archived' AND OLD.content_hash = NEW.content_hash AND OLD.name = NEW.name AND OLD.slug = NEW.slug AND OLD.version = NEW.version THEN
                        RETURN NEW;
                    ELSE
                        RAISE EXCEPTION 'Cannot modify a published dataset. Create a new dataset version instead.';
                    END IF;
                END IF;
                RETURN NEW;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE TRIGGER trg_block_published_dataset_mutation
        BEFORE UPDATE OR DELETE ON evaluation_datasets
        FOR EACH ROW
        EXECUTE FUNCTION block_published_dataset_mutation();
        """
    )

    # 4. Database triggers for published dataset tasks immutability
    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_published_dataset_task_mutation()
        RETURNS TRIGGER AS $$
        DECLARE
            ds_status VARCHAR(32);
            target_ds_id UUID;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                target_ds_id := OLD.dataset_id;
            ELSE
                target_ds_id := NEW.dataset_id;
            END IF;

            SELECT status INTO ds_status FROM evaluation_datasets WHERE id = target_ds_id;

            IF ds_status = 'published' THEN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'Cannot delete tasks from a published dataset. Published datasets are immutable.';
                ELSIF TG_OP = 'UPDATE' THEN
                    RAISE EXCEPTION 'Cannot modify tasks in a published dataset. Published datasets are immutable.';
                ELSIF TG_OP = 'INSERT' THEN
                    RAISE EXCEPTION 'Cannot add tasks to a published dataset. Published datasets are immutable.';
                END IF;
            END IF;

            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            ELSE
                RETURN NEW;
            END IF;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE TRIGGER trg_block_published_dataset_task_mutation
        BEFORE INSERT OR UPDATE OR DELETE ON evaluation_tasks
        FOR EACH ROW
        EXECUTE FUNCTION block_published_dataset_task_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_block_published_dataset_task_mutation ON evaluation_tasks;")
    op.execute("DROP FUNCTION IF EXISTS block_published_dataset_task_mutation();")
    op.execute("DROP TRIGGER IF EXISTS trg_block_published_dataset_mutation ON evaluation_datasets;")
    op.execute("DROP FUNCTION IF EXISTS block_published_dataset_mutation();")
    op.drop_table("evaluation_tasks")
    op.drop_table("evaluation_datasets")
