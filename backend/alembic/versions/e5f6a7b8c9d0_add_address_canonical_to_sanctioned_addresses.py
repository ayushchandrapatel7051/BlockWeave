"""Add address_canonical column to sanctioned_addresses

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-11-25 13:45:00.000000

The application stores every address lower-cased because that is the
lookup convention (see src/risk/sanctions.py, src/attribution/vasp_matcher.py).
For Bitcoin and Tron that is lossy: Base58 is case-sensitive, so a
lower-cased address cannot be checksum-validated and is rejected outright
by the chain explorers. The current sanctions registry contains corrupt
Bitcoin entries for exactly this reason.

This column keeps the original-cased address alongside the lower-cased
lookup key, so chain-API calls can use the canonical form while every
existing lookup keeps working unchanged.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'sanctioned_addresses',
        sa.Column('address_canonical', sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f('ix_sanctioned_addresses_address_canonical'),
        'sanctioned_addresses',
        ['address_canonical'],
    )


def downgrade() -> None:
    op.drop_index(
        op.f('ix_sanctioned_addresses_address_canonical'),
        table_name='sanctioned_addresses',
    )
    op.drop_column('sanctioned_addresses', 'address_canonical')
