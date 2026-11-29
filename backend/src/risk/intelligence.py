"""
Known-risk intelligence lookup over the existing SanctionedAddress database.

This is a thin, read-only, deterministic layer on top of the repository's
existing ``SanctionedAddress`` model. It does NOT create a second sanctions
table and it does NOT seed any data — it only answers structured questions
about addresses already present in the database (populated via
``scripts/import_sanctions.py`` from the real OFAC SDN list).

Separation of concerns
-----------------------
A sanctioned-address hit is a *known-risk* signal and is deliberately kept
apart from the behavioral anomaly model. It is never mixed into the Isolation
Forest feature vector. A verified match is a strong, high-confidence signal
and should dominate the final risk verdict; the behavioral model contributes
supporting evidence only.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from src.models import SanctionedAddress
from src.risk.features import normalize_address
from src.utils.logger import logger


@dataclass
class SanctionEvidence:
    """Structured result of a sanctioned-address lookup."""

    matched: bool
    address: str
    chain: str
    entity_name: Optional[str] = None
    sanction_type: Optional[str] = None
    description: Optional[str] = None
    source: Optional[str] = None
    listed_date: Optional[str] = None  # ISO-8601 string when available

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SanctionIntelligence:
    """Deterministic read-only lookups against ``SanctionedAddress``.

    Address normalization mirrors the storage convention used by the rest of
    the app (lower-cased; see ``scripts/import_sanctions.py`` and
    ``src.risk.sanctions``). We normalize the query the same way so lookups
    line up with how rows were stored.
    """

    def __init__(self, db: Session):
        self.db = db

    def check_address(self, address: str, chain: str) -> SanctionEvidence:
        """Return structured evidence for a single (address, chain) pair."""
        normalized = normalize_address(address, chain)
        if not normalized:
            return SanctionEvidence(matched=False, address=address, chain=chain)

        try:
            row = (
                self.db.query(SanctionedAddress)
                .filter(
                    SanctionedAddress.chain == chain,
                    SanctionedAddress.address == normalized,
                )
                .first()
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.error(f"Sanction lookup failed for {address} ({chain}): {exc}")
            return SanctionEvidence(matched=False, address=address, chain=chain)

        if not row:
            return SanctionEvidence(matched=False, address=address, chain=chain)

        listed = None
        if getattr(row, "listed_date", None):
            try:
                listed = row.listed_date.isoformat()
            except Exception:  # pragma: no cover - defensive
                listed = None

        return SanctionEvidence(
            matched=True,
            address=normalized,
            chain=chain,
            entity_name=row.entity_name,
            sanction_type=row.sanction_type,
            description=row.description,
            source=row.source,
            listed_date=listed,
        )

    def check_addresses(
        self, addresses: List[str], chain: str
    ) -> Dict[str, SanctionEvidence]:
        """Batch variant. Returns a mapping keyed by normalized address.

        Only matched addresses are guaranteed present; callers should treat a
        missing key as "no match". A single query is issued for efficiency.
        """
        normalized_map: Dict[str, str] = {}
        for addr in addresses:
            norm = normalize_address(addr, chain)
            if norm:
                normalized_map[norm] = addr

        if not normalized_map:
            return {}

        results: Dict[str, SanctionEvidence] = {}
        try:
            rows = (
                self.db.query(SanctionedAddress)
                .filter(
                    SanctionedAddress.chain == chain,
                    SanctionedAddress.address.in_(list(normalized_map.keys())),
                )
                .all()
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.error(f"Batch sanction lookup failed ({chain}): {exc}")
            return {}

        for row in rows:
            listed = None
            if getattr(row, "listed_date", None):
                try:
                    listed = row.listed_date.isoformat()
                except Exception:  # pragma: no cover - defensive
                    listed = None
            results[row.address] = SanctionEvidence(
                matched=True,
                address=row.address,
                chain=chain,
                entity_name=row.entity_name,
                sanction_type=row.sanction_type,
                description=row.description,
                source=row.source,
                listed_date=listed,
            )
        return results
