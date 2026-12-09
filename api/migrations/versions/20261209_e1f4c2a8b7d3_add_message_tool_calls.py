"""add tool calls to messages

Revision ID: e1f4c2a8b7d3
Revises: d7b2f4a9c611
Create Date: 2026-12-09 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "e1f4c2a8b7d3"
down_revision: str | Sequence[str] | None = "d7b2f4a9c611"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("tool_calls", models.types.JSONColumn(), server_default=sa.text("'[]'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("messages", "tool_calls")
