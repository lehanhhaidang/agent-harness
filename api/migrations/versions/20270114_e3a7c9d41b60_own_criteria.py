"""Criteria written by the admin: shared by an evaluation or of one question, and the verdict on each answer."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn, LongText

revision = "e3a7c9d41b60"
down_revision = "d9b5f3a62e18"
branch_labels = None
depends_on = None

ROWS, RUNS, ANSWERS = "evaluation_dataset_rows", "evaluation_runs", "evaluation_answers"


def upgrade() -> None:
    op.add_column(ROWS, sa.Column("criterion", LongText(), nullable=True))
    op.add_column(RUNS, sa.Column("criteria", JSONColumn(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column(ANSWERS, sa.Column("criterion", LongText(), nullable=True))
    op.add_column(ANSWERS, sa.Column("verdicts", JSONColumn(), server_default=sa.text("'[]'"), nullable=False))


def downgrade() -> None:
    op.drop_column(ANSWERS, "verdicts")
    op.drop_column(ANSWERS, "criterion")
    op.drop_column(RUNS, "criteria")
    op.drop_column(ROWS, "criterion")
