"""add history_enabled and conversation updated_at index

Revision ID: f9a2d5e81b04
Revises: e3b7c1d48a03
Create Date: 2026-12-07 02:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f9a2d5e81b04"
down_revision: str | Sequence[str] | None = "e3b7c1d48a03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEPLOYMENTS = sa.table("deployments", sa.column("history_enabled", sa.Boolean()))


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("deployments", sa.Column("history_enabled", sa.Boolean(), nullable=True))
    op.get_bind().execute(sa.update(_DEPLOYMENTS).values(history_enabled=True))
    op.alter_column("deployments", "history_enabled", existing_type=sa.Boolean(), nullable=False)

    op.drop_index("ix_conversations_workspace_deployment_user", table_name="conversations")
    op.create_index(
        "ix_conversations_workspace_deployment_user",
        "conversations",
        ["workspace_id", "deployment_id", "end_user_id", "updated_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_conversations_workspace_deployment_user", table_name="conversations")
    op.create_index(
        "ix_conversations_workspace_deployment_user",
        "conversations",
        ["workspace_id", "deployment_id", "end_user_id"],
        unique=False,
    )
    op.drop_column("deployments", "history_enabled")
