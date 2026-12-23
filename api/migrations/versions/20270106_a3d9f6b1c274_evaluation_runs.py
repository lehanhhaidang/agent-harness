"""Question sets and evaluations of agents."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import SchemaItem

from models.types import JSONColumn

revision = "a3d9f6b1c274"
down_revision = "e2a7c5d8b931"
branch_labels = None
depends_on = None

DATASETS, ROWS = "evaluation_datasets", "evaluation_dataset_rows"
RUNS, ANSWERS = "evaluation_runs", "evaluation_answers"


def _text(name: str, length: int | None = None, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(length=length) if length else sa.Text(), nullable=nullable)


def _integer(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def _json(name: str) -> sa.Column:
    return sa.Column(name, JSONColumn(), nullable=False)


def _foreign_key(table: str, column: str, target: str, ondelete: str = "CASCADE") -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def _owned(table: str) -> list[SchemaItem]:
    return [
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        _foreign_key(table, "workspace_id", "workspaces"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def upgrade() -> None:
    op.create_table(
        DATASETS,
        _text("name", 255),
        *_owned(DATASETS),
        sa.UniqueConstraint("workspace_id", "name", name=op.f(f"uq_{DATASETS}_workspace_id_name")),
    )
    op.create_table(
        ROWS,
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        _integer("position"),
        _text("question"),
        _text("expected_answer", nullable=True),
        *_owned(ROWS),
        _foreign_key(ROWS, "dataset_id", DATASETS),
        sa.UniqueConstraint("dataset_id", "position", name=op.f(f"uq_{ROWS}_dataset_id_position")),
    )
    op.create_table(
        RUNS,
        sa.Column("dataset_id", sa.Uuid(), nullable=True),
        _text("dataset_name", 255),
        sa.Column("app_id", sa.Uuid(), nullable=True),
        _text("app_name", 255),
        _json("variants"),
        _json("metrics"),
        _text("judge_provider", 64, nullable=True),
        _text("judge_model", 200, nullable=True),
        _text("embedding_provider", 64, nullable=True),
        _text("embedding_model", 200, nullable=True),
        sa.Column("use_tools", sa.Boolean(), nullable=False),
        _text("status", 32),
        _text("error_code", 64, nullable=True),
        _integer("judge_requests"),
        _integer("judge_input_tokens"),
        _integer("judge_output_tokens"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_owned(RUNS),
        _foreign_key(RUNS, "dataset_id", DATASETS, "SET NULL"),
        _foreign_key(RUNS, "app_id", "apps", "SET NULL"),
    )
    op.create_index("ix_evaluation_runs_workspace_created", RUNS, ["workspace_id", "created_at"])
    op.create_table(
        ANSWERS,
        sa.Column("run_id", sa.Uuid(), nullable=False),
        _integer("position"),
        _integer("variant"),
        _text("question"),
        _text("expected_answer", nullable=True),
        _text("status", 32),
        _integer("attempts"),
        _text("answer"),
        _json("contexts"),
        _json("tools"),
        _json("scores"),
        _json("problems"),
        _text("error_code", 64, nullable=True),
        _integer("input_tokens"),
        _integer("output_tokens"),
        _integer("latency_ms"),
        *_owned(ANSWERS),
        _foreign_key(ANSWERS, "run_id", RUNS),
        sa.UniqueConstraint("run_id", "position", "variant", name=op.f(f"uq_{ANSWERS}_run_id_position_variant")),
    )


def downgrade() -> None:
    for table in (ANSWERS, RUNS, ROWS, DATASETS):
        op.drop_table(table)
