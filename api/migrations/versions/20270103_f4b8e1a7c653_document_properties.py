"""Properties of documents, the fields a knowledge base declares, and an app's conditions on them."""

import sqlalchemy as sa
from alembic import op

from models.types import JSONColumn

revision = "f4b8e1a7c653"
down_revision = "e7a3c5d92b14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "knowledge_bases", sa.Column("property_fields", JSONColumn(), server_default=sa.text("'[]'"), nullable=False)
    )
    op.add_column("documents", sa.Column("properties", JSONColumn(), server_default=sa.text("'{}'"), nullable=False))
    op.add_column(
        "app_knowledge_bases", sa.Column("filters", JSONColumn(), server_default=sa.text("'[]'"), nullable=False)
    )


def downgrade() -> None:
    op.drop_column("app_knowledge_bases", "filters")
    op.drop_column("documents", "properties")
    op.drop_column("knowledge_bases", "property_fields")
