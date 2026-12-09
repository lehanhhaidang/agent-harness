"""add tool imports

Revision ID: b7d2e4f6a815
Revises: a3c9e5d1f207
Create Date: 2026-12-10 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "b7d2e4f6a815"
down_revision: str | Sequence[str] | None = "a3c9e5d1f207"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tool_imports",
        sa.Column("workspace_id", models.types.StringUUID(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("identifier", sa.String(length=64), nullable=False),
        sa.Column("document", models.types.LongText(), nullable=False),
        sa.Column("server_url", models.types.LongText(), nullable=False),
        sa.Column("operations", models.types.JSONColumn(), nullable=False),
        sa.Column("http_form", models.types.JSONColumn(), nullable=True),
        sa.Column("encrypted_auth", models.types.LongText(), nullable=True),
        sa.Column("id", models.types.StringUUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_tool_imports_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_imports")),
        sa.UniqueConstraint("workspace_id", "identifier", name=op.f("uq_tool_imports_workspace_id_identifier")),
    )


def downgrade() -> None:
    op.drop_table("tool_imports")
