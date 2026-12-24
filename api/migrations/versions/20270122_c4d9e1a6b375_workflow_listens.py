"""Workflows started by a stream of events."""

import sqlalchemy as sa
from alembic import op

revision = "c4d9e1a6b375"
down_revision = "a9e4c2d7f851"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflows", sa.Column("listens", sa.Boolean(), server_default=sa.text("false"), nullable=False))


def downgrade() -> None:
    op.drop_column("workflows", "listens")
