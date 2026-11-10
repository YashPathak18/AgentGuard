"""Phase 4 migration: policies, policy_rules, provenance_records, approval_requests, and policy immutability trigger.

Revision ID: 004_phase4_security_policy
Revises: 003_phase3_gateway
Create Date: 2026-11-07
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "004_phase4_security_policy"
down_revision: Union[str, None] = "003_phase3_gateway"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. policies table
    op.create_table(
        "policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("default_action", sa.String(32), nullable=False, server_default="deny"),
        sa.Column("config_hash", sa.String(64), nullable=True),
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
        sa.UniqueConstraint("project_id", "name", "version", name="uq_policy_project_name_version"),
    )
    op.create_index("ix_policies_project_id", "policies", ["project_id"])
    op.create_index("ix_policies_project_status", "policies", ["project_id", "status"])

    # 2. policy_rules table
    op.create_table(
        "policy_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_index", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=False),
        sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("policy_id", "rule_index", name="uq_policy_rule_index"),
    )
    op.create_index("ix_policy_rules_policy_id", "policy_rules", ["policy_id"])

    # 3. Add columns to gateway_sessions
    op.add_column(
        "gateway_sessions",
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policies.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "gateway_sessions",
        sa.Column("approval_mode", sa.String(32), nullable=False, server_default="human"),
    )
    op.add_column(
        "gateway_sessions",
        sa.Column("is_tainted", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_gateway_sessions_policy_id", "gateway_sessions", ["policy_id"])

    # 4. provenance_records table
    op.create_table(
        "provenance_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("gateway_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tool_call_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tool_calls.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("trust_label", sa.String(32), nullable=False),
        sa.Column("raw_output_hash", sa.String(64), nullable=False),
        sa.Column("fingerprints", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("extracted_entities", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_provenance_records_session_id", "provenance_records", ["session_id"])
    op.create_index("ix_provenance_records_tool_call_id", "provenance_records", ["tool_call_id"])
    op.create_index("ix_provenance_records_project_id", "provenance_records", ["project_id"])
    op.create_index(
        "ix_provenance_session_trust", "provenance_records", ["session_id", "trust_label"]
    )

    # 5. approval_requests table
    op.create_table(
        "approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("gateway_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tool_call_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tool_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "policy_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policy_rules.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tool_name", sa.String(255), nullable=False),
        sa.Column("tool_version", sa.Integer(), nullable=True),
        sa.Column("arguments", postgresql.JSONB(), nullable=False),
        sa.Column("arguments_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "decided_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("execution_call_id", postgresql.UUID(as_uuid=True), nullable=True),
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
    op.create_index("ix_approval_requests_session_id", "approval_requests", ["session_id"])
    op.create_index("ix_approval_requests_tool_call_id", "approval_requests", ["tool_call_id"])
    op.create_index("ix_approval_requests_project_id", "approval_requests", ["project_id"])
    op.create_index(
        "ix_approvals_session_status", "approval_requests", ["session_id", "status"]
    )
    op.create_index(
        "ix_approvals_project_status", "approval_requests", ["project_id", "status"]
    )

    # 6. Database triggers for published policy immutability
    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_published_policy_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status = 'published' THEN
                    RAISE EXCEPTION 'Cannot delete a published policy. Published policies are immutable.';
                END IF;
                RETURN OLD;
            ELSIF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'published' THEN
                    -- Allow archival transition only: status can change from 'published' to 'archived'
                    IF NEW.status = 'archived' AND OLD.config_hash = NEW.config_hash AND OLD.name = NEW.name AND OLD.version = NEW.version THEN
                        RETURN NEW;
                    ELSE
                        RAISE EXCEPTION 'Cannot modify a published policy. Create a new policy version instead.';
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
        CREATE TRIGGER trg_block_published_policy_mutation
        BEFORE UPDATE OR DELETE ON policies
        FOR EACH ROW
        EXECUTE FUNCTION block_published_policy_mutation();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION block_published_policy_rules_mutation()
        RETURNS TRIGGER AS $$
        DECLARE
            parent_status VARCHAR(32);
            target_policy_id UUID;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                target_policy_id := OLD.policy_id;
            ELSE
                target_policy_id := NEW.policy_id;
            END IF;

            SELECT status INTO parent_status FROM policies WHERE id = target_policy_id;

            IF parent_status = 'published' THEN
                RAISE EXCEPTION 'Cannot insert, update or delete rules of a published policy.';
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
        CREATE TRIGGER trg_block_published_policy_rules_mutation
        BEFORE INSERT OR UPDATE OR DELETE ON policy_rules
        FOR EACH ROW
        EXECUTE FUNCTION block_published_policy_rules_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_block_published_policy_rules_mutation ON policy_rules;")
    op.execute("DROP FUNCTION IF EXISTS block_published_policy_rules_mutation();")
    op.execute("DROP TRIGGER IF EXISTS trg_block_published_policy_mutation ON policies;")
    op.execute("DROP FUNCTION IF EXISTS block_published_policy_mutation();")

    op.drop_table("approval_requests")
    op.drop_table("provenance_records")
    op.drop_index("ix_gateway_sessions_policy_id", table_name="gateway_sessions")
    op.drop_column("gateway_sessions", "is_tainted")
    op.drop_column("gateway_sessions", "approval_mode")
    op.drop_column("gateway_sessions", "policy_id")
    op.drop_table("policy_rules")
    op.drop_table("policies")
