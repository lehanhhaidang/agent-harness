"""let workflow runs wait for agents and people (spec P4-05, items 5, 9, and 12)

Revision ID: a6e4c9d2f751
Revises: f3d8b2c6a417
Create Date: 2026-12-18 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "a6e4c9d2f751"
down_revision: str | Sequence[str] | None = "f3d8b2c6a417"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("apps", sa.Column("workflow_id", models.types.StringUUID(), nullable=True))
    op.add_column("apps", sa.Column("workflow_node", sa.String(length=40), nullable=True))
    op.create_foreign_key(
        op.f("fk_apps_workflow_id_workflows"), "apps", "workflows", ["workflow_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index(op.f("ix_apps_workflow_id"), "apps", ["workflow_id"], unique=False)
    op.add_column("workflow_node_runs", sa.Column("waiting_on", models.types.StringUUID(), nullable=True))
    op.create_index(op.f("ix_workflow_node_runs_waiting_on"), "workflow_node_runs", ["waiting_on"], unique=False)
    op.create_table(
        "workflow_requests",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("run_id", models.types.StringUUID(), nullable=False),
        sa.Column("node_key", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("message", models.types.LongText(), nullable=False),
        sa.Column("details", models.types.JSONColumn(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("answer", models.types.JSONColumn(), nullable=True),
        sa.Column("decided_by", sa.String(length=64), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["workflow_runs.id"], name=op.f("fk_workflow_requests_run_id_workflow_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workflow_requests_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_requests")),
    )
    op.create_index(op.f("ix_workflow_requests_run_id"), "workflow_requests", ["run_id"], unique=False)
    op.create_index(
        "ix_workflow_requests_workspace_id_status", "workflow_requests", ["workspace_id", "status"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema. Hidden agents of workflows go with the link to their workflow."""
    op.drop_index("ix_workflow_requests_workspace_id_status", table_name="workflow_requests")
    op.drop_index(op.f("ix_workflow_requests_run_id"), table_name="workflow_requests")
    op.drop_table("workflow_requests")
    op.drop_index(op.f("ix_workflow_node_runs_waiting_on"), table_name="workflow_node_runs")
    op.drop_column("workflow_node_runs", "waiting_on")
    op.execute("DELETE FROM apps WHERE managed = 'workflow_agent'")
    op.drop_index(op.f("ix_apps_workflow_id"), table_name="apps")
    op.drop_constraint(op.f("fk_apps_workflow_id_workflows"), "apps", type_="foreignkey")
    op.drop_column("apps", "workflow_node")
    op.drop_column("apps", "workflow_id")
