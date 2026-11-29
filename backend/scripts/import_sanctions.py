#!/usr/bin/env python
"""
Import digital-currency addresses from the OFAC SDN list.

The SDN XML carries crypto addresses as <id> entries whose idType looks like
"Digital Currency Address - XBT". We pull those, decide the chain from the
address format (falling back to the idType hint), and load the supported ones.

Usage (from backend/, venv active):
    python -m scripts.import_sanctions                  # fetch from treasury.gov
    python -m scripts.import_sanctions --file sdn.xml   # use a local download
    python -m scripts.import_sanctions --reset

Nothing is fabricated here: if the download fails the script exits rather than
inventing addresses. Download manually from:
    https://sanctionslist.ofac.treas.gov/Home/SdnList
"""
import argparse
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.blockchain import BlockchainFactory  # noqa: E402
from src.database.session import SessionLocal, engine, Base  # noqa: E402
from src.models import SanctionedAddress  # noqa: E402

SDN_URL = "https://www.treasury.gov/ofac/downloads/sdn.xml"

# OFAC idType suffix -> our chain name. Suffixes not listed are unsupported.
SUFFIX_TO_CHAIN = {
    "XBT": "bitcoin",
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "ETC": None,
    "TRX": "tron",
    "USDT": None,   # ambiguous chain; resolved by address format
    "USDC": None,
    "XMR": None,
    "LTC": None,
    "BCH": None,
    "BSV": None,
    "ZEC": None,
    "DASH": None,
    "XVG": None,
    "ARB": None,
    "BSC": None,
}


def fetch_xml(local: str | None) -> bytes:
    if local:
        path = Path(local)
        if not path.exists():
            raise FileNotFoundError(f"{path} not found")
        print(f"  reading {path}")
        return path.read_bytes()

    print(f"  downloading {SDN_URL}")
    req = urllib.request.Request(SDN_URL, headers={"User-Agent": "blockchain-intel/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:  # noqa: S310
        return resp.read()


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def detect_chain(address: str, suffix: str) -> str | None:
    """Prefer address-format detection; fall back to the OFAC currency hint."""
    detected = BlockchainFactory.detect_chain(address)
    if detected:
        return detected
    return SUFFIX_TO_CHAIN.get(suffix)


def parse_entries(raw: bytes):
    """Yield (address, chain, entity_name, currency_suffix)."""
    root = ET.fromstring(raw)
    seen = set()
    total_crypto = 0
    for entry in root.iter():
        if strip_ns(entry.tag) != "sdnEntry":
            continue

        name_parts = []
        for child in entry:
            t = strip_ns(child.tag)
            if t in ("firstName", "lastName") and child.text:
                name_parts.append(child.text.strip())
        entity_name = " ".join(name_parts) or "Unknown SDN entity"

        for node in entry.iter():
            if strip_ns(node.tag) != "id":
                continue
            id_type = id_number = None
            for f in node:
                ft = strip_ns(f.tag)
                if ft == "idType":
                    id_type = (f.text or "").strip()
                elif ft == "idNumber":
                    id_number = (f.text or "").strip()
            if not id_type or not id_number:
                continue
            if "digital currency address" not in id_type.lower():
                continue

            total_crypto += 1
            suffix = id_type.rsplit("-", 1)[-1].strip().upper()
            chain = detect_chain(id_number, suffix)
            if not chain:
                continue
            key = (chain, id_number.lower())
            if key in seen:
                continue
            seen.add(key)
            yield id_number, chain, entity_name, suffix

    print(f"  crypto addresses in SDN file : {total_crypto}")


def load(rows, reset: bool) -> tuple[int, int]:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    added = skipped = enriched = 0
    try:
        if reset:
            deleted = (
                db.query(SanctionedAddress)
                .filter(SanctionedAddress.sanction_type == "OFAC")
                .delete()
            )
            db.commit()
            print(f"  reset: removed {deleted} existing OFAC rows")

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        for address, chain, entity_name, suffix in rows:
            key = address.lower()
            exists = (
                db.query(SanctionedAddress)
                .filter(
                    SanctionedAddress.chain == chain,
                    SanctionedAddress.address == key,
                )
                .first()
            )
            if exists:
                # Rows imported before the canonical-address column existed
                # carry only the lower-cased form. Backfill the original
                # casing so Base58 chains can actually be queried — this is
                # an enrichment, not a replacement.
                if not exists.address_canonical:
                    exists.address_canonical = address
                    enriched += 1
                else:
                    skipped += 1
                continue
            db.add(
                SanctionedAddress(
                    address=key,
                    address_canonical=address,
                    chain=chain,
                    entity_name=entity_name[:500],
                    sanction_type="OFAC",
                    description=f"OFAC SDN digital currency address ({suffix})",
                    source="OFAC SDN List (sdn.xml)",
                    listed_date=now,
                )
            )
            added += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return added, skipped + enriched


def summarise() -> None:
    db = SessionLocal()
    try:
        rows = db.query(SanctionedAddress).all()
        by_chain: dict[str, int] = {}
        for r in rows:
            by_chain[r.chain] = by_chain.get(r.chain, 0) + 1
        print(f"\n  table total : {len(rows)}")
        if by_chain:
            print("  by chain    : " + ", ".join(f"{k}={v}" for k, v in sorted(by_chain.items())))
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Import OFAC sanctioned crypto addresses")
    ap.add_argument("--file", help="path to a locally downloaded sdn.xml")
    ap.add_argument("--reset", action="store_true", help="remove existing OFAC rows first")
    args = ap.parse_args()

    print("Importing OFAC sanctions...")
    try:
        raw = fetch_xml(args.file)
        rows = list(parse_entries(raw))
        print(f"  supported-chain addresses    : {len(rows)}")
        added, skipped = load(rows, reset=args.reset)
        print(f"\n  inserted : {added}")
        print(f"  already present : {skipped}")
        summarise()
    except Exception as exc:  # noqa: BLE001
        print(f"\nFAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        print(
            "\nIf the download was blocked, grab sdn.xml manually from\n"
            "  https://sanctionslist.ofac.treas.gov/Home/SdnList\n"
            "then rerun with:  python -m scripts.import_sanctions --file sdn.xml",
            file=sys.stderr,
        )
        sys.exit(1)
    print("\nDone.")
