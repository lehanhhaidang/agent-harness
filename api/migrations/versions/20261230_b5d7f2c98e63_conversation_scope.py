"""The place a channel conversation belongs to, so a private chat is not continued in a shared channel."""

import sqlalchemy as sa
from alembic import op

revision = "b5d7f2c98e63"
down_revision = "a4c6e1b87d52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("scope", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "scope")
