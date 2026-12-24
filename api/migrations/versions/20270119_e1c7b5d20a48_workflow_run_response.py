"""The answer a run gives to the webhook call that started it."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "e1c7b5d20a48"
down_revision = "d7f1a4c93e65"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("response", JSONColumn(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflow_runs", "response")
