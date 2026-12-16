"""add schedule and webhook triggers to workflows (spec P4-05, item 4)

Revision ID: b2f7d4e8c916
Revises: a6e4c9d2f751
Create Date: 2026-12-18 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2f7d4e8c916"
down_revision: str | Sequence[str] | None = "a6e4c9d2f751"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("workflows", sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("workflows", sa.Column("webhook_token", sa.String(length=64), nullable=True))
    op.create_index(op.f("ix_workflows_next_run_at"), "workflows", ["next_run_at"], unique=False)
    op.create_unique_constraint(op.f("uq_workflows_webhook_token"), "workflows", ["webhook_token"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("uq_workflows_webhook_token"), "workflows", type_="unique")
    op.drop_index(op.f("ix_workflows_next_run_at"), table_name="workflows")
    op.drop_column("workflows", "webhook_token")
    op.drop_column("workflows", "next_run_at")
