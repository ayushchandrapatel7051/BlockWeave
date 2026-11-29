#!/usr/bin/env python
"""Seed confirmed Ethereum exploiters, Lazarus/DPRK wallets, drainers, and
Tornado Cash privacy-pool contracts into ``sanctioned_addresses``.

Idempotent: existing rows are preserved (or enriched with canonical casing).
Supplements the OFAC SDN list imported via ``scripts/import_sanctions.py``.

Usage (from backend/, venv active):
    python -m scripts.seed_eth_threats
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.session import Base, SessionLocal, engine  # noqa: E402
from src.models import SanctionedAddress  # noqa: E402
from src.risk.eth_intelligence import (  # noqa: E402
    ETHEREUM_KNOWN_THREATS,
    ETHEREUM_MIXER_CONTRACTS,
)


def seed_ethereum_threats() -> dict:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    added = 0
    skipped = 0
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        entries = list(ETHEREUM_KNOWN_THREATS)
        # Also ensure Tornado Cash contracts (OFAC sanctioned) are present
        for addr, label in ETHEREUM_MIXER_CONTRACTS.items():
            if label.startswith("Tornado Cash"):
                entries.append(
                    (
                        addr,
                        label,
                        "OFAC",
                        f"OFAC-sanctioned Ethereum privacy mixer contract ({label})",
                        "OFAC SDN / Tornado Cash Registry",
                    )
                )

        for address, entity_name, sanction_type, description, source in entries:
            key = address.strip().lower()
            existing = (
                db.query(SanctionedAddress)
                .filter(
                    SanctionedAddress.chain == "ethereum",
                    SanctionedAddress.address == key,
                )
                .first()
            )
            if existing:
                skipped += 1
                continue

            db.add(
                SanctionedAddress(
                    address=key,
                    address_canonical=address.strip(),
                    chain="ethereum",
                    entity_name=entity_name[:500],
                    sanction_type=sanction_type,
                    description=description,
                    source=source,
                    listed_date=now,
                )
            )
            added += 1

        db.commit()
        total_eth = (
            db.query(SanctionedAddress)
            .filter(SanctionedAddress.chain == "ethereum")
            .count()
        )
        return {"added": added, "skipped": skipped, "total_ethereum": total_eth}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    stats = seed_ethereum_threats()
    print(
        f"Ethereum threat intelligence seeded: added={stats['added']}, "
        f"already_present={stats['skipped']}, "
        f"total_ethereum_rows={stats['total_ethereum']}"
    )
