#!/usr/bin/env python
"""
Non-destructive Alembic state repair.

Problem this solves
-------------------
Databases initialized via SQLAlchemy's ``Base.metadata.create_all()`` (the
API's ``init_db()``) contain the full schema but have no ``alembic_version``
row. A subsequent ``alembic upgrade head`` then tries to re-create the tables
and fails with::

    psycopg2.errors.DuplicateTable: relation "users" already exists

Fix: inspect the schema and STAMP the revision that matches what actually
exists (stamping only writes the ``alembic_version`` row — it never touches
data or DDL). Any pending migrations can then be applied normally with
``alembic upgrade head``.

Usage:
    python -m scripts.alembic_preflight           # repair if needed
    python -m scripts.alembic_preflight --check    # exit 1 if repair needed

Revision signature table — extend when adding migrations:
    revision -> schema feature that proves the migration was applied.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect, text  # noqa: E402

from src.database.session import engine  # noqa: E402
from src.utils.logger import logger  # noqa: E402

CORE_TABLES = ("users", "cases", "analyses", "vasp_clusters", "sanctioned_addresses")

# A table introduced by one migration has an empty column signature.
MIGRATION_SIGNATURES = (
    ("a1b2c3d4e5f6", "analyses", {"graph_data"}),
    ("c3d4e5f6a7b8", "cases", {"owner_name", "wallet_address", "chain", "timeframe", "primary_analysis_id"}),
    ("d4e5f6a7b8c9", "analyses", {"risk_assessment"}),
    ("e5f6a7b8c9d0", "sanctioned_addresses", {"address_canonical"}),
    ("f6a7b8c9d0e1", "bigdata_jobs", set()),
    ("a7b8c9d0e1f2", "watchlist_wallets", set()),
    ("b8c9d0e1f2a3", "case_activity_events", set()),
)


def determine_revision(inspector) -> str | None:
    """Return the newest revision whose schema signature is present."""
    tables = set(inspector.get_table_names())
    if not tables.intersection(CORE_TABLES):
        return None
    missing = set(CORE_TABLES) - tables
    if missing:
        raise ValueError(f"Incomplete database schema. Missing core tables: {', '.join(sorted(missing))}")

    revision = "683cc89d5f63"
    for rev, table, columns in MIGRATION_SIGNATURES:
        if table not in tables or (columns and not columns.issubset(col["name"] for col in inspector.get_columns(table))):
            break
        revision = rev
    return revision


def main(check_only: bool = False) -> int:
    with engine.connect() as conn:
        has_alembic_table = "alembic_version" in inspect(conn).get_table_names()
        current: str | None = None
        if has_alembic_table:
            row = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            current = row

    if current:
        logger.info(f"Alembic state OK: version {current} (no repair needed)")
        print(f"alembic state OK: {current}")
        return 0

    try:
        revision = determine_revision(inspect(engine))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    if revision is None:
        logger.info("No schema to stamp — alembic will create everything")
        print("fresh database: nothing to stamp")
        return 0

    if check_only:
        print(f"MISMATCH: schema exists without alembic state (would stamp {revision})")
        return 1

    from alembic.config import Config
    from alembic import command

    alembic_cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    logger.info(f"Stamping alembic revision {revision} (schema already exists)")
    command.stamp(alembic_cfg, revision)
    print(f"stamped {revision}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only report, do not stamp")
    args = parser.parse_args()
    sys.exit(main(check_only=args.check))
