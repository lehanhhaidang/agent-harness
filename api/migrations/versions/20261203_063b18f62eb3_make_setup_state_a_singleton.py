"""make setup state a singleton

Revision ID: 063b18f62eb3
Revises: c79b8e4995b3
Create Date: 2026-12-03 02:29:23.766632

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

import models.types


# revision identifiers, used by Alembic.
revision: str = '063b18f62eb3'
down_revision: Union[str, Sequence[str], None] = 'c79b8e4995b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'setup_state',
        sa.Column('singleton_key', sa.String(length=16), nullable=False, server_default='default'),
    )
    op.alter_column('setup_state', 'singleton_key', server_default=None)
    op.create_unique_constraint(op.f('uq_setup_state_singleton_key'), 'setup_state', ['singleton_key'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('uq_setup_state_singleton_key'), 'setup_state', type_='unique')
    op.drop_column('setup_state', 'singleton_key')
