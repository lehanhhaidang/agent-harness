"""add deployment rate limits and active run index

Revision ID: c4e8a17b3f90
Revises: f9a2d5e81b04
Create Date: 2026-12-08 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import models.types

# revision identifiers, used by Alembic.
revision: str = "c4e8a17b3f90"
down_revision: str | Sequence[str] | None = "f9a2d5e81b04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEPLOYMENTS = sa.table("deployments", sa.column("rate_limits", models.types.JSONColumn()))


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("deployments", sa.Column("rate_limits", models.types.JSONColumn(), nullable=True))
    op.get_bind().execute(sa.update(_DEPLOYMENTS).values(rate_limits={}))
    op.alter_column("deployments", "rate_limits", existing_type=models.types.JSONColumn(), nullable=False)
    op.create_index(
        "ix_messages_deployment_status_created",
        "messages",
        ["workspace_id", "deployment_id", "status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_messages_deployment_status_created", table_name="messages")
    op.drop_column("deployments", "rate_limits")
