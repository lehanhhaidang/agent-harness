"""Persist test fixtures, selected ports and node attempts."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn, LongText, StringUUID

revision = "b8f19c3d25e6"
down_revision = "a7d9e3f5b201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workflows", sa.Column("error_workflow_id", StringUUID(), sa.ForeignKey("workflows.id", ondelete="SET NULL"))
    )
    op.create_index("ix_workflows_error_workflow_id", "workflows", ["error_workflow_id"])
    op.add_column("workflow_runs", sa.Column("execution", JSONColumn(), server_default="{}", nullable=False))
    op.add_column("workflow_node_runs", sa.Column("ports", JSONColumn(), server_default="{}", nullable=False))
    op.add_column("workflow_node_runs", sa.Column("wake_at", sa.DateTime(timezone=True)))
    op.create_index("ix_workflow_node_runs_wake_at", "workflow_node_runs", ["wake_at"])
    op.create_table(
        "workflow_pins",
        sa.Column("id", StringUUID(), primary_key=True),
        sa.Column("workspace_id", StringUUID(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_key", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("outputs", JSONColumn(), nullable=False),
        sa.Column("workflow_id", StringUUID(), sa.ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", StringUUID(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("handle", sa.String(32), nullable=False),
        sa.Column("source_run_id", StringUUID(), nullable=True),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.UniqueConstraint(
            "workspace_id", "workflow_id", "account_id", "node_key", "handle", name="uq_workflow_pin_owner_port"
        ),
    )
    op.create_table(
        "workflow_node_attempts",
        sa.Column("id", StringUUID(), primary_key=True),
        sa.Column("workspace_id", StringUUID(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_key", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("outputs", JSONColumn(), nullable=False),
        sa.Column("run_id", StringUUID(), sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolution", JSONColumn()),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("inputs", JSONColumn(), nullable=False),
        sa.Column("ports", JSONColumn(), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", LongText()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("run_id", "node_key", "attempt", name="uq_workflow_node_attempt"),
    )
    op.create_index("ix_workflow_node_attempts_workspace_id", "workflow_node_attempts", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_workflows_error_workflow_id", table_name="workflows")
    op.drop_column("workflows", "error_workflow_id")
    op.drop_index("ix_workflow_node_runs_wake_at", table_name="workflow_node_runs")
    op.drop_column("workflow_node_runs", "wake_at")
    op.drop_table("workflow_node_attempts")
    op.drop_table("workflow_pins")
    op.drop_column("workflow_node_runs", "ports")
    op.drop_column("workflow_runs", "execution")
