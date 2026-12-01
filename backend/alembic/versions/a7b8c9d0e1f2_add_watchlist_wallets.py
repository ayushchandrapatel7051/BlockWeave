"""Add the shared wallet watchlist."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "watchlist_wallets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("address", sa.String(255), nullable=False),
        sa.Column("chain", sa.String(50), nullable=False),
        sa.Column("label", sa.String(160), nullable=True),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("analyses.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("chain", "address", name="uq_watchlist_wallet_chain_address"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("watchlist_wallets")
