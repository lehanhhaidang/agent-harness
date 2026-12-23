"""Limits per workspace for agents, knowledge bases, documents, and storage."""

import sqlalchemy as sa
from alembic import op

revision = "f2a9c4e71b06"
down_revision = "e6c2d8f40a71"
branch_labels = None
depends_on = None

TABLE = "workspace_quotas"
COLUMNS = ("agents", "knowledge_bases", "documents", "storage_mb")


def upgrade() -> None:
    for column in COLUMNS:
        op.add_column(TABLE, sa.Column(column, sa.BigInteger(), nullable=True))
    # An empty value now means the installation's default, and 0 no limit. A limit of 0 tokens meant "no tokens".
    op.execute(sa.text("UPDATE workspace_quotas SET monthly_tokens = 1 WHERE monthly_tokens = 0"))


def downgrade() -> None:
    op.execute(sa.text("UPDATE workspace_quotas SET monthly_tokens = NULL WHERE monthly_tokens = 0"))
    for column in reversed(COLUMNS):
        op.drop_column(TABLE, column)
