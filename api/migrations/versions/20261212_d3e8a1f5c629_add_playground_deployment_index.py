"""add the one-playground-per-app index

Revision ID: d3e8a1f5c629
Revises: b8d1f3a6c742
Create Date: 2026-12-12 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d3e8a1f5c629"
down_revision: str | Sequence[str] | None = "b8d1f3a6c742"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().dialect.name == "postgresql":
        op.create_index(
            "uq_deployments_app_playground",
            "deployments",
            ["app_id"],
            unique=True,
            postgresql_where=sa.column("kind") == "playground",
        )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("uq_deployments_app_playground", table_name="deployments")
