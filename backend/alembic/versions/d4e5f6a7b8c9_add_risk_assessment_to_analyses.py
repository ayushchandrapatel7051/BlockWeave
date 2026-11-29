"""Add risk_assessment JSON column to analyses

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-25 13:30:00.000000

The risk engine produces a full assessment (model provenance, additive score
breakdown, per-feature behavioral attributions, evidence quality, graph
features). Until now only risk_score / risk_level / risk_factors were
persisted, so everything else was discarded at the API boundary. This
column stores the complete assessment as JSON.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('analyses', sa.Column('risk_assessment', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('analyses', 'risk_assessment')
