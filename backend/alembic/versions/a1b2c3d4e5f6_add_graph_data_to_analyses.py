"""add graph_data to analyses

Revision ID: a1b2c3d4e5f6
Revises: 683cc89d5f63
Create Date: 2026-09-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '683cc89d5f63'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('analyses', sa.Column('graph_data', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('analyses', 'graph_data')
