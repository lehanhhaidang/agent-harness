"""add managed apps and knowledge bases for the Setup Agent (spec P4-03)

The Setup Agent becomes the only Admin UI assistant, so every existing `console` deployment is turned off; the
harness creates the Setup Agent's own when the API starts.

Revision ID: d4b8f2a6c913
Revises: c7a3e5d91b24
Create Date: 2026-12-17 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4b8f2a6c913"
down_revision: str | Sequence[str] | None = "c7a3e5d91b24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("apps", sa.Column("managed", sa.String(32), nullable=True))
    op.add_column("apps", sa.Column("managed_version", sa.String(64), nullable=True))
    op.add_column("knowledge_bases", sa.Column("managed", sa.String(32), nullable=True))
    op.execute("UPDATE deployments SET enabled = false WHERE kind = 'console'")


def downgrade() -> None:
    """Downgrade schema. Managed apps and knowledge bases would become visible, so they are deleted."""
    op.execute("DELETE FROM apps WHERE managed IS NOT NULL")
    op.execute("DELETE FROM knowledge_bases WHERE managed IS NOT NULL")
    op.drop_column("knowledge_bases", "managed")
    op.drop_column("apps", "managed_version")
    op.drop_column("apps", "managed")
