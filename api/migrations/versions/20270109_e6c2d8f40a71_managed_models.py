"""Provider keys of the installation and the models they lend to workspaces."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import SchemaItem

revision = "e6c2d8f40a71"
down_revision = "d4b7a2e95c18"
branch_labels = None
depends_on = None

CREDENTIALS = "system_credentials"
MODELS = "workspace_managed_models"
USAGE = "workspace_model_usage"
QUOTAS = "workspace_quotas"


def _foreign_key(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_{column}_{target}")
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=name, ondelete=ondelete)


def _base(table: str) -> list[SchemaItem]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _owned(table: str) -> list[SchemaItem]:
    return [
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        _foreign_key(table, "workspace_id", "workspaces", "CASCADE"),
        *_base(table),
    ]


def upgrade() -> None:
    op.create_table(
        CREDENTIALS,
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("encrypted_values", sa.Text(), nullable=False),
        *_base(CREDENTIALS),
        sa.UniqueConstraint("label", name=op.f(f"uq_{CREDENTIALS}_label")),
    )
    op.create_table(
        MODELS,
        sa.Column("alias", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("system_credential_id", sa.Uuid(), nullable=False),
        sa.Column("upstream_model", sa.String(length=200), nullable=False),
        *_owned(MODELS),
        _foreign_key(MODELS, "system_credential_id", CREDENTIALS, "RESTRICT"),
        sa.UniqueConstraint("workspace_id", "alias", name=op.f(f"uq_{MODELS}_workspace_id_alias")),
    )
    op.create_index(op.f(f"ix_{MODELS}_system_credential_id"), MODELS, ["system_credential_id"])
    op.create_table(
        USAGE,
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("alias", sa.String(length=200), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("upstream_model", sa.String(length=200), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        *_owned(USAGE),
        sa.UniqueConstraint(
            "workspace_id", "month", "alias", "provider", "upstream_model", name=op.f(f"uq_{USAGE}_month")
        ),
    )
    op.create_table(
        QUOTAS,
        sa.Column("monthly_tokens", sa.BigInteger(), nullable=True),
        *_owned(QUOTAS),
        sa.UniqueConstraint("workspace_id", name=op.f(f"uq_{QUOTAS}_workspace_id")),
    )


def downgrade() -> None:
    for table in (QUOTAS, USAGE, MODELS, CREDENTIALS):
        op.drop_table(table)
