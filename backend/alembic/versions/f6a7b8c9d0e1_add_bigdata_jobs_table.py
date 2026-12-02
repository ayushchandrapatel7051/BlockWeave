"""Add bigdata_jobs table for asynchronous Hadoop/Spark job tracking

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-11-29 19:50:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bigdata_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("job_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("network", sa.String(length=32), nullable=True),
        sa.Column("progress_message", sa.String(length=500), nullable=True),
        sa.Column("records_processed", sa.Integer(), nullable=True),
        sa.Column("duration_seconds", sa.DECIMAL(12, 4), nullable=True),
        sa.Column("parameters", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("submitted_by", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        if_not_exists=True,
    )
    op.create_index("ix_bigdata_jobs_job_type", "bigdata_jobs", ["job_type"], if_not_exists=True)
    op.create_index("ix_bigdata_jobs_status", "bigdata_jobs", ["status"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_bigdata_jobs_status", table_name="bigdata_jobs")
    op.drop_index("ix_bigdata_jobs_job_type", table_name="bigdata_jobs")
    op.drop_table("bigdata_jobs")
