"""add added_models and removed_models to provider_credentials (spec P5-later-01)

Revision ID: a7d9e3f5b201
Revises: f6c8d2e4a197
Create Date: 2026-12-23 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "a7d9e3f5b201"
down_revision: str | Sequence[str] | None = "f6c8d2e4a197"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "provider_credentials",
        sa.Column("added_models", models.types.JSONColumn(), server_default="[]", nullable=False),
    )
    op.add_column(
        "provider_credentials",
        sa.Column("removed_models", models.types.JSONColumn(), server_default="[]", nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("provider_credentials", "removed_models")
    op.drop_column("provider_credentials", "added_models")
