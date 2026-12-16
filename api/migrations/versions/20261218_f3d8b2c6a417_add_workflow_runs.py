"""add workflow runs and node runs (spec P4-05)

Revision ID: f3d8b2c6a417
Revises: e9c1a7f3b528
Create Date: 2026-12-18 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "f3d8b2c6a417"
down_revision: str | Sequence[str] | None = "e9c1a7f3b528"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _workspace(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{table}_workspace_id_workspaces"), ondelete="CASCADE"
    )


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "workflow_runs",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("workflow_id", models.types.StringUUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("trigger", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("graph", models.types.JSONColumn(), nullable=False),
        sa.Column("start", models.types.JSONColumn(), nullable=False),
        sa.Column("outputs", models.types.JSONColumn(), nullable=False),
        sa.Column("started_by", models.types.StringUUID(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", models.types.LongText(), nullable=True),
        sa.Column("stop_requested", sa.Boolean(), nullable=False),
        sa.Column("working_ms", sa.Integer(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(
            ["started_by"], ["accounts.id"], name=op.f("fk_workflow_runs_started_by_accounts"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"], ["workflows.id"], name=op.f("fk_workflow_runs_workflow_id_workflows"), ondelete="CASCADE"
        ),
        _workspace("workflow_runs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
    )
    op.create_index(
        "ix_workflow_runs_workspace_id_workflow_id_created_at",
        "workflow_runs",
        ["workspace_id", "workflow_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "workflow_node_runs",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_id", models.types.StringUUID(), nullable=False),
        sa.Column("node_key", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("handle", sa.String(length=32), nullable=True),
        sa.Column("inputs", models.types.JSONColumn(), nullable=False),
        sa.Column("outputs", models.types.JSONColumn(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", models.types.LongText(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_base(),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["workflow_runs.id"],
            name=op.f("fk_workflow_node_runs_run_id_workflow_runs"),
            ondelete="CASCADE",
        ),
        _workspace("workflow_node_runs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_node_runs")),
        sa.UniqueConstraint("run_id", "node_key", name=op.f("uq_workflow_node_runs_run_id_node_key")),
    )
    op.create_index(op.f("ix_workflow_node_runs_workspace_id"), "workflow_node_runs", ["workspace_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_workflow_node_runs_workspace_id"), table_name="workflow_node_runs")
    op.drop_table("workflow_node_runs")
    op.drop_index("ix_workflow_runs_workspace_id_workflow_id_created_at", table_name="workflow_runs")
    op.drop_table("workflow_runs")
