"""add provider credentials

Revision ID: 3607a52cb8c9
Revises: 063b18f62eb3
Create Date: 2026-12-03 03:33:24.418820

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import models.types


# revision identifiers, used by Alembic.
revision: str = '3607a52cb8c9'
down_revision: Union[str, Sequence[str], None] = '063b18f62eb3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('provider_credentials',
    sa.Column('workspace_id', models.types.StringUUID(), nullable=False),
    sa.Column('provider', sa.String(length=64), nullable=False),
    sa.Column('encrypted_values', models.types.LongText(), nullable=False),
    sa.Column('id', models.types.StringUUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_provider_credentials_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_provider_credentials')),
    sa.UniqueConstraint('workspace_id', 'provider', name=op.f('uq_provider_credentials_workspace_id_provider'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('provider_credentials')
