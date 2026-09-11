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

# Ordered migration chain (oldest first). Each entry maps a revision to a
# check proving that revision (and everything before it) is present.
MIGRATION_SIGNATURES = [
    ("683cc89d5f63", None),  # base migration — any core table proves it
    # a1b2c3d4e5f6 added analyses.graph_data
    ("a1b2c3d4e5f6", ("analyses", "graph_data")),
    # c3d4e5f6a7b8 added cases.owner_name/wallet_address/chain/timeframe/
    # primary_analysis_id
    ("c3d4e5f6a7b8", ("cases", "owner_name")),
]

CORE_TABLES = ("users", "cases", "analyses", "vasp_clusters", "sanctioned_addresses")


def table_exists(inspector, table: str) -> bool:
    return table in inspector.get_table_names()


def column_exists(inspector, table: str, column: str) -> bool:
    try:
        return column in {c["name"] for c in inspector.get_columns(table)}
    except Exception:
        return False


def determine_revision(inspector) -> str | None:
    """Return the newest revision whose schema signature is present."""
    if not table_exists(inspector, "users"):
        # Fresh database — nothing stamped; let alembic create everything.
        return None

    revision = "683cc89d5f63"  # users table exists -> base migration applied
    for rev, signature in MIGRATION_SIGNATURES[1:]:
        table, column = signature
        if table_exists(inspector, table) and column_exists(inspector, table, column):
            revision = rev
        else:
            break
    return revision


def main(check_only: bool = False) -> int:
    with engine.connect() as conn:
        has_alembic_table = table_exists(inspect(conn), "alembic_version")
        current: str | None = None
        if has_alembic_table:
            row = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            current = row

    if current:
        logger.info(f"Alembic state OK: version {current} (no repair needed)")
        print(f"alembic state OK: {current}")
        return 0

    inspector = inspect(engine)
    if not table_exists(inspector, "users"):
        logger.info("Fresh database (no schema) — alembic will create everything")
        print("fresh database: nothing to stamp")
        return 0

    revision = determine_revision(inspector)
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
