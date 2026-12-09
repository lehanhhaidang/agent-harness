"""add tool credentials

Revision ID: a3c9e5d1f207
Revises: e1f4c2a8b7d3
Create Date: 2026-12-10 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "a3c9e5d1f207"
down_revision: str | Sequence[str] | None = "e1f4c2a8b7d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tool_credentials",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("plugin", sa.String(length=64), nullable=False),
        sa.Column("encrypted_values", models.types.LongText(), nullable=False),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_tool_credentials_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_credentials")),
        sa.UniqueConstraint("workspace_id", "plugin", name=op.f("uq_tool_credentials_workspace_id_plugin")),
    )


def downgrade() -> None:
    op.drop_table("tool_credentials")
