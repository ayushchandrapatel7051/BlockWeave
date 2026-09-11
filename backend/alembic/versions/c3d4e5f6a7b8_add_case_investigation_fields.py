"""Add wallet-investigation fields to cases

Revision ID: c3d4e5f6a7b8
Revises: a1b2c3d4e5f6
Create Date: 2026-09-11 21:00:00.000000

Adds the fields captured when a case is created from a wallet analysis:
owner_name, wallet_address, chain, timeframe and a primary_analysis_id
reference so the case can reopen the exact transaction graph it was
created from.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('cases', sa.Column('owner_name', sa.String(length=255), nullable=True))
    op.add_column('cases', sa.Column('wallet_address', sa.String(length=255), nullable=True))
    op.add_column('cases', sa.Column('chain', sa.String(length=50), nullable=True))
    op.add_column('cases', sa.Column('timeframe', sa.String(length=20), nullable=True))
    op.add_column('cases', sa.Column('primary_analysis_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_cases_wallet_address'), 'cases', ['wallet_address'])
    op.create_foreign_key(
        'cases_primary_analysis_id_fkey',
        'cases',
        'analyses',
        ['primary_analysis_id'],
        ['id'],
    )


def downgrade() -> None:
    op.drop_constraint('cases_primary_analysis_id_fkey', 'cases', type_='foreignkey')
    op.drop_index(op.f('ix_cases_wallet_address'), table_name='cases')
    op.drop_column('cases', 'primary_analysis_id')
    op.drop_column('cases', 'timeframe')
    op.drop_column('cases', 'chain')
    op.drop_column('cases', 'wallet_address')
    op.drop_column('cases', 'owner_name')
