#!/usr/bin/env python
"""
Seed the vasp_clusters table.

Usage (from backend/, venv active):
    python -m scripts.seed_vasp_db
    python -m scripts.seed_vasp_db --reset   # wipe table first

Idempotent: existing (chain, address) rows are updated, not duplicated.
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.session import SessionLocal, engine, Base  # noqa: E402
from src.models import VASPCluster  # noqa: E402
from scripts.vasp_seed_data import all_vasps, TOTAL  # noqa: E402


def seed(reset: bool = False) -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    added = updated = 0
    try:
        if reset:
            deleted = db.query(VASPCluster).delete()
            db.commit()
            print(f"  reset: removed {deleted} existing rows")

        for chain, address, name, addr_type, confidence, verified in all_vasps():
            key = address.lower()
            row = (
                db.query(VASPCluster)
                .filter(VASPCluster.chain == chain, VASPCluster.address == key)
                .first()
            )
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            if row:
                row.vasp_name = name
                row.vasp_type = "exchange"
                row.address_type = addr_type
                row.confidence = confidence
                row.verified = verified
                row.source = "public_labels_seed"
                row.last_verified = now if verified else None
                updated += 1
            else:
                db.add(
                    VASPCluster(
                        vasp_name=name,
                        vasp_type="exchange",
                        chain=chain,
                        address=key,
                        address_type=addr_type,
                        cluster_id=f"{name.lower().replace('.', '').replace(' ', '_')}_{chain}",
                        confidence=confidence,
                        source="public_labels_seed",
                        verified=verified,
                        last_verified=now if verified else None,
                    )
                )
                added += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    print(f"\n  seed data rows : {TOTAL}")
    print(f"  inserted       : {added}")
    print(f"  updated        : {updated}")
    return added + updated


def summarise() -> None:
    db = SessionLocal()
    try:
        rows = db.query(VASPCluster).all()
        by_chain: dict[str, int] = {}
        by_vasp: dict[str, int] = {}
        verified = 0
        for r in rows:
            by_chain[r.chain] = by_chain.get(r.chain, 0) + 1
            by_vasp[r.vasp_name] = by_vasp.get(r.vasp_name, 0) + 1
            verified += bool(r.verified)

        print(f"\n  table total    : {len(rows)}  ({verified} verified)")
        print("  by chain       : " + ", ".join(f"{k}={v}" for k, v in sorted(by_chain.items())))
        print("  distinct VASPs : " + str(len(by_vasp)))
        top = sorted(by_vasp.items(), key=lambda kv: -kv[1])[:5]
        print("  top            : " + ", ".join(f"{k}({v})" for k, v in top))
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Seed VASP cluster database")
    ap.add_argument("--reset", action="store_true", help="delete existing rows first")
    args = ap.parse_args()

    print("Seeding VASP clusters...")
    try:
        seed(reset=args.reset)
        summarise()
    except Exception as exc:  # noqa: BLE001
        print(f"\nFAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
    print("\nDone. NOTE: labels are from public sources, not authoritative.")
