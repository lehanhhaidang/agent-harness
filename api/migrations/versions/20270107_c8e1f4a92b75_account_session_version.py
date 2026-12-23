"""End an account's other sessions when its password changes."""

import sqlalchemy as sa
from alembic import op

revision = "c8e1f4a92b75"
down_revision = "a3d9f6b1c274"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("session_version", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("accounts", "session_version")
