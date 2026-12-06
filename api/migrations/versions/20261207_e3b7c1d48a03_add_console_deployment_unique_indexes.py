"""add console deployment unique indexes

Revision ID: e3b7c1d48a03
Revises: c4f2a8b19e02
Create Date: 2026-12-07 02:02:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3b7c1d48a03"
down_revision: str | Sequence[str] | None = "c4f2a8b19e02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().dialect.name == "postgresql":
        op.create_index(
            "uq_deployments_workspace_app_console",
            "deployments",
            ["workspace_id", "app_id"],
            unique=True,
            postgresql_where=sa.column("kind") == "console",
        )
        op.create_index(
            "uq_deployments_workspace_active_console",
            "deployments",
            ["workspace_id"],
            unique=True,
            postgresql_where=(sa.column("kind") == "console") & sa.column("enabled").is_(True),
        )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("uq_deployments_workspace_active_console", table_name="deployments")
        op.drop_index("uq_deployments_workspace_app_console", table_name="deployments")
