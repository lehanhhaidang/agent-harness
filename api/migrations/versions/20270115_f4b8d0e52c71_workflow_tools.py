"""Workflows offered to agents as tools."""

import sqlalchemy as sa
from alembic import op

from models.types import LongText, StringUUID

revision = "f4b8d0e52c71"
down_revision = "e3a7c9d41b60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflow_tools",
        sa.Column("workspace_id", StringUUID(), nullable=False),
        sa.Column("workflow_id", StringUUID(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("description", LongText(), nullable=False),
        sa.Column("id", StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workflow_id"], ["workflows.id"], name=op.f("fk_workflow_tools_workflow_id_workflows"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workflow_tools_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_tools")),
        sa.UniqueConstraint("workflow_id", name=op.f("uq_workflow_tools_workflow_id")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_workflow_tools_workspace_id_name")),
    )


def downgrade() -> None:
    op.drop_table("workflow_tools")
