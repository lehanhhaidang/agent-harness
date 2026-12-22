"""The section a chunk belongs to."""

import sqlalchemy as sa
from alembic import op

revision = "e7a3c5d92b14"
down_revision = "d9f1b7e4c208"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("segments", sa.Column("heading", sa.String(200), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("segments", "heading")
