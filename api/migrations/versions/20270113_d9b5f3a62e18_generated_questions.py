"""Question sets generated from documents: their status and progress, and where each question comes from."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "d9b5f3a62e18"
down_revision = "c4e8b1d7f390"
branch_labels = None
depends_on = None

DATASETS, ROWS = "evaluation_datasets", "evaluation_dataset_rows"


def upgrade() -> None:
    op.add_column(DATASETS, sa.Column("status", sa.String(length=32), server_default="ready", nullable=False))
    op.add_column(DATASETS, sa.Column("generation", JSONColumn(), nullable=True))
    op.add_column(ROWS, sa.Column("source", JSONColumn(), nullable=True))


def downgrade() -> None:
    op.drop_column(ROWS, "source")
    op.drop_column(DATASETS, "generation")
    op.drop_column(DATASETS, "status")
