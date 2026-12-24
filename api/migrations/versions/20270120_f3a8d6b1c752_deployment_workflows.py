"""The workflows an API deployment's keys may call."""

import sqlalchemy as sa
from alembic import op

from models.types import StringUUID

revision = "f3a8d6b1c752"
down_revision = "e1c7b5d20a48"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "deployment_workflows",
        sa.Column("id", StringUUID(), nullable=False),
        sa.Column("workspace_id", StringUUID(), nullable=False),
        sa.Column("deployment_id", StringUUID(), nullable=False),
        sa.Column("workflow_tool_id", StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["deployment_id"], ["deployments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workflow_tool_id"], ["workflow_tools.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("deployment_id", "workflow_tool_id"),
    )
    op.create_index(op.f("ix_deployment_workflows_workflow_tool_id"), "deployment_workflows", ["workflow_tool_id"])


def downgrade() -> None:
    op.drop_table("deployment_workflows")
