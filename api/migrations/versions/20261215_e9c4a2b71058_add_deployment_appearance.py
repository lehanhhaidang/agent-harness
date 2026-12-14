"""add appearance json column to deployments

Revision ID: e9c4a2b71058
Revises: d3e8a1f5c629
Create Date: 2026-12-15 02:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "e9c4a2b71058"
down_revision: str | Sequence[str] | None = "d3e8a1f5c629"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "deployments",
        sa.Column("appearance", models.types.JSONColumn(), nullable=False, server_default=sa.text("'{}'")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("deployments", "appearance")
