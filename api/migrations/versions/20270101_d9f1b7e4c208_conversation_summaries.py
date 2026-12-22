"""Summaries of the older part of long conversations."""

import sqlalchemy as sa
from alembic import op

revision = "d9f1b7e4c208"
down_revision = "c6e8a3d1af74"
branch_labels = None
depends_on = None

TABLE = "conversation_summaries"


def upgrade() -> None:
    op.add_column("apps", sa.Column("summarize_history", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.create_table(
        TABLE,
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("covered_until", sa.Uuid(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f(f"fk_{TABLE}_workspace_id_workspaces"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f(f"fk_{TABLE}_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["covered_until"], ["messages.id"], name=op.f(f"fk_{TABLE}_covered_until_messages"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("conversation_id", name=op.f(f"uq_{TABLE}_conversation_id")),
    )
    op.create_index(op.f(f"ix_{TABLE}_covered_until"), TABLE, ["covered_until"])


def downgrade() -> None:
    op.drop_table(TABLE)
    op.drop_column("apps", "summarize_history")
