"""The highest number or latest time each Remove duplicates step has handled."""

import sqlalchemy as sa
from alembic import op

from models.types import StringUUID

revision = "d7f1a4c93e65"
down_revision = "b6d0f2a74e93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflow_marks",
        sa.Column("id", StringUUID(), nullable=False),
        sa.Column("workspace_id", StringUUID(), nullable=False),
        sa.Column("workflow_id", StringUUID(), nullable=False),
        sa.Column("node", sa.String(length=100), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("value", sa.String(length=64), nullable=True),
        sa.Column("pending_value", sa.String(length=64), nullable=True),
        sa.Column("pending_run_id", StringUUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workflow_id"], ["workflows.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_id", "node"),
    )
    op.create_index(op.f("ix_workflow_marks_pending_run_id"), "workflow_marks", ["pending_run_id"])


def downgrade() -> None:
    op.drop_table("workflow_marks")
