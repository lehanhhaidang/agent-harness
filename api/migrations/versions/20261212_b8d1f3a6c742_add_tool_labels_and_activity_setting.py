"""add tool labels on approval requests and the app's tool activity setting

Revision ID: b8d1f3a6c742
Revises: a4c7e2f9b318
Create Date: 2026-12-10 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "b8d1f3a6c742"
down_revision: str | Sequence[str] | None = "a4c7e2f9b318"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("apps", sa.Column("show_tool_activity", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("approval_requests", sa.Column("label", sa.String(length=100), nullable=True))
    op.add_column(
        "approval_requests",
        sa.Column("argument_descriptions", models.types.JSONColumn(), server_default=sa.text("'{}'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("approval_requests", "argument_descriptions")
    op.drop_column("approval_requests", "label")
    op.drop_column("apps", "show_tool_activity")
