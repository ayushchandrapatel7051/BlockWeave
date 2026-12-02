#!/usr/bin/env python
"""Load the bundled exchange wallet registry.

From backend/: python -m scripts.seed_vasp_db
Use --reset only to rebuild the table from the bundled labels.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from sqlalchemy import text, tuple_
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.session import Base, SessionLocal, engine  # noqa: E402
from src.models import VASPCluster  # noqa: E402
from src.utils.provider_names import canonical_provider_name  # noqa: E402
from scripts.vasp_seed_data import all_vasps  # noqa: E402

DATA_FILE = Path(__file__).with_name("data") / "ethereum_exchange_wallets.json"
LEGACY_SOURCE = "public_labels_seed"


class WalletLabel(NamedTuple):
    provider: str
    address_type: str
    confidence: int
    verified: bool
    source: str


def load_labels():
    labels = {}
    for chain, address, name, address_type, confidence, verified in all_vasps():
        labels[chain, address.lower()] = WalletLabel(
            canonical_provider_name(name), address_type, confidence, verified, LEGACY_SOURCE,
        )

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    for group in data["labels"]:
        source = data["sources"][group["source"]]
        if len(source) > 255 or urlsplit(source).scheme != "https" or not urlsplit(source).hostname:
            raise ValueError(f"Invalid wallet label source: {source}")
        provider = canonical_provider_name(group["provider"])
        for address in group["addresses"]:
            if not re.fullmatch(r"0x[a-f0-9]{40}", address) or int(address, 16) == 0:
                raise ValueError(f"Invalid Ethereum address: {address}")
            key = "ethereum", address
            old = labels.get(key)
            if old and old.provider.casefold() != provider.casefold():
                raise ValueError(f"Bundled exchange labels conflict for {address}: {old.provider} / {provider}")
            address_type = group.get("address_type") or (old.address_type if old else "unknown")
            labels[key] = WalletLabel(
                provider, address_type, old.confidence if old else 80, old.verified if old else False, source,
            )
    return labels


def seed_labels(db: Session, labels: dict[tuple[str, str], WalletLabel], reset: bool = False):
    # Registry rows predate a unique key. Serialize seed writes with other table writers.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("LOCK TABLE vasp_clusters IN SHARE ROW EXCLUSIVE MODE"))
    if reset:
        print(f"  reset: removed {db.query(VASPCluster).delete()} existing rows")

    existing = {}
    keys = list(labels)
    for start in range(0, len(keys), 1000):
        for row in db.query(VASPCluster).filter(tuple_(VASPCluster.chain, VASPCluster.address).in_(keys[start:start + 1000])):
            existing.setdefault((row.chain, row.address), []).append(row)

    added = updated = conflicts = 0
    for (chain, address), label in labels.items():
        rows = existing.get((chain, address))
        if rows:
            if any(canonical_provider_name(row.vasp_name).casefold() != label.provider.casefold() for row in rows):
                conflicts += 1
                continue
            for row in rows:
                if label.source == LEGACY_SOURCE or row.source not in (LEGACY_SOURCE, label.source):
                    continue
                source_changed = row.source != label.source
                type_changed = not row.verified and row.address_type != label.address_type
                if source_changed or type_changed:
                    row.source = label.source
                    if type_changed:
                        row.address_type = label.address_type
                    updated += 1
            continue

        db.add(VASPCluster(
            chain=chain, address=address, vasp_name=label.provider, vasp_type="exchange",
            address_type=label.address_type, confidence=label.confidence, verified=label.verified,
            source=label.source, cluster_id=f"{label.provider.lower().replace('.', '').replace(' ', '_')}_{chain}",
        ))
        added += 1

    return added, updated, conflicts


def seed(reset: bool = False) -> int:
    labels = load_labels()
    engine.echo = False
    Base.metadata.create_all(bind=engine)
    with SessionLocal.begin() as db:
        added, updated, conflicts = seed_labels(db, labels, reset)
        db.flush()
        total = db.query(VASPCluster).count()

    print(f"  bundled labels          : {len(labels)}")
    print(f"  inserted                : {added}")
    print(f"  source records updated  : {updated}")
    print(f"  existing conflicts kept : {conflicts}")
    print(f"  registry wallets        : {total}")
    return added + updated


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the exchange wallet registry")
    parser.add_argument("--reset", action="store_true", help="delete existing rows first")
    args = parser.parse_args()
    try:
        seed(reset=args.reset)
    except Exception as exc:
        print(f"Registry seed failed: {exc}", file=sys.stderr)
        sys.exit(1)
