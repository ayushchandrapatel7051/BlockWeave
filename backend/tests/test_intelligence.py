"""Unit tests for the sanctioned-address intelligence lookup."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.models import SanctionedAddress
from src.risk.intelligence import SanctionEvidence, SanctionIntelligence


def _add(db, address, chain, **kwargs):
    row = SanctionedAddress(
        address=address.lower(),
        chain=chain,
        entity_name=kwargs.get("entity_name"),
        sanction_type=kwargs.get("sanction_type"),
        description=kwargs.get("description"),
        source=kwargs.get("source"),
        listed_date=kwargs.get("listed_date"),
    )
    db.add(row)
    db.commit()
    return row


def test_exact_match_returns_all_fields(db_session):
    listed = datetime(2022, 4, 5, 0, 0, 0, tzinfo=timezone.utc)
    _add(
        db_session,
        "0xABC123",
        "ethereum",
        entity_name="Test Entity",
        sanction_type="OFAC",
        description="Test description",
        source="OFAC SDN List",
        listed_date=listed,
    )
    intel = SanctionIntelligence(db_session)
    ev = intel.check_address("0xABC123", "ethereum")

    assert isinstance(ev, SanctionEvidence)
    assert ev.matched is True
    assert ev.entity_name == "Test Entity"
    assert ev.sanction_type == "OFAC"
    assert ev.description == "Test description"
    assert ev.source == "OFAC SDN List"
    assert ev.listed_date == listed.isoformat()
    assert ev.chain == "ethereum"


def test_match_is_case_insensitive_via_normalization(db_session):
    _add(db_session, "0xdeadbeef", "ethereum", sanction_type="OFAC")
    intel = SanctionIntelligence(db_session)
    # Query with mixed case; storage + lookup both normalize to lower.
    ev = intel.check_address("0xDEADBEEF", "ethereum")
    assert ev.matched is True


def test_chain_specific_match(db_session):
    # Same address string sanctioned on ethereum only.
    _add(db_session, "0xabc", "ethereum", sanction_type="OFAC")
    intel = SanctionIntelligence(db_session)

    assert intel.check_address("0xabc", "ethereum").matched is True
    # Different chain must NOT match.
    assert intel.check_address("0xabc", "bitcoin").matched is False


def test_non_match(db_session):
    intel = SanctionIntelligence(db_session)
    ev = intel.check_address("0xnothere", "ethereum")
    assert ev.matched is False
    assert ev.entity_name is None


def test_empty_address_is_safe(db_session):
    intel = SanctionIntelligence(db_session)
    ev = intel.check_address("", "ethereum")
    assert ev.matched is False


def test_batch_lookup(db_session):
    _add(db_session, "0xaaa", "ethereum", sanction_type="OFAC")
    _add(db_session, "0xbbb", "ethereum", sanction_type="UN")
    intel = SanctionIntelligence(db_session)

    results = intel.check_addresses(
        ["0xAAA", "0xBBB", "0xCCC"], "ethereum"
    )
    assert set(results.keys()) == {"0xaaa", "0xbbb"}
    assert results["0xaaa"].matched is True
    assert results["0xbbb"].sanction_type == "UN"


def test_batch_lookup_empty_input(db_session):
    intel = SanctionIntelligence(db_session)
    assert intel.check_addresses([], "ethereum") == {}
