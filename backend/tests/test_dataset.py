"""Tests for the training-data harvester's address handling.

The sanctions registry stores every address lower-cased, because that is the
lookup convention used across the application. For Bitcoin and Tron that is
lossy: Base58 is case-sensitive, so the lower-cased form is rejected by the
chain explorers and its checksum cannot be verified.

The harvester therefore has to use the *canonical* (original-cased) address
for chain-API calls and for validation, while keeping the lower-cased form
for de-duplication and for the contamination filter.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence

from src.blockchain.base import BlockchainAPIError, Transaction
from src.models import SanctionedAddress
from src.risk.dataset import (
    TrainingDataHarvester,
    build_profile_band,
    build_time_band,
)

# A real Bitcoin address (checksum-valid) and its lower-cased form.
BITCOIN_CANONICAL = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
BITCOIN_LOWERED = BITCOIN_CANONICAL.lower()

# A real Tron address (Base58Check, 0x41 version byte).
TRON_CANONICAL = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
TRON_LOWERED = TRON_CANONICAL.lower()


def _harvester(db_session, chains=("bitcoin", "tron", "ethereum")):
    return TrainingDataHarvester(db_session, chains=chains)


def test_candidate_positives_use_the_canonical_casing(db_session):
    db_session.add(
        SanctionedAddress(
            address=BITCOIN_LOWERED,
            address_canonical=BITCOIN_CANONICAL,
            chain="bitcoin",
            sanction_type="OFAC",
        )
    )
    db_session.commit()

    candidates = _harvester(db_session).candidate_positives("bitcoin")

    assert candidates == [BITCOIN_CANONICAL]
    assert BITCOIN_CANONICAL not in [c.lower() for c in candidates]


def test_positives_without_a_canonical_form_fall_back_to_the_stored_one(db_session):
    db_session.add(
        SanctionedAddress(
            address=BITCOIN_LOWERED,
            address_canonical=None,
            chain="bitcoin",
            sanction_type="OFAC",
        )
    )
    db_session.commit()

    candidates = _harvester(db_session).candidate_positives("bitcoin")

    assert candidates == [BITCOIN_LOWERED]


def test_a_canonical_address_with_a_broken_checksum_is_rejected(db_session):
    """One character changed from a real address invalidates the checksum."""
    db_session.add(
        SanctionedAddress(
            address="12ankp2idkuhede2yfpdd4dfgenrutkupl",
            address_canonical="12aNKp2iDKuhEde2YfPdd4DFGenRUTKupL",
            chain="bitcoin",
            sanction_type="OFAC",
        )
    )
    db_session.add(
        SanctionedAddress(
            address="1a1zp1ep5qgefi2dmptftl5slmv7divfnz",
            address_canonical="1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNZ",
            chain="bitcoin",
            sanction_type="OFAC",
        )
    )
    db_session.commit()

    harvester = _harvester(db_session)
    assert harvester.candidate_positives("bitcoin") == ["12aNKp2iDKuhEde2YfPdd4DFGenRUTKupL"]
    assert harvester.stats.positives_invalid_address == 1


def test_tron_positives_are_checksum_validated_when_canonical_is_known(db_session):
    db_session.add(
        SanctionedAddress(
            address=TRON_LOWERED,
            address_canonical=TRON_CANONICAL,
            chain="tron",
            sanction_type="OFAC",
        )
    )
    db_session.commit()

    assert _harvester(db_session).candidate_positives("tron") == [TRON_CANONICAL]


def test_the_contamination_filter_still_matches_the_lower_cased_key(db_session):
    """Sanctioned lookups use the normalised key, not the canonical form."""
    db_session.add(
        SanctionedAddress(
            address=BITCOIN_LOWERED,
            address_canonical=BITCOIN_CANONICAL,
            chain="bitcoin",
            sanction_type="OFAC",
        )
    )
    db_session.commit()

    sanctioned = _harvester(db_session).sanctioned_addresses("bitcoin")

    assert BITCOIN_LOWERED in sanctioned
    assert BITCOIN_CANONICAL not in sanctioned


class _AlwaysRateLimited:
    """Stand-in chain API that always answers 429."""

    def __init__(self):
        self.calls = 0

    async def get_transactions(self, address, limit=None):
        self.calls += 1
        raise RuntimeError("429, message='Too Many Requests'")


class _AlwaysEtherscanLimited:
    """Stand-in for the Etherscan free tier exhausting its quota.

    Etherscan answers **HTTP 200** with a body saying
    ``"Max rate limit reached"``; its client turns that into a
    :class:`BlockchainAPIError` whose message carries no status code at
    all. The harvester has to recognise that shape, otherwise the chain
    is never abandoned.
    """

    def __init__(self):
        self.calls = 0

    async def get_transactions(self, address, limit=None):
        self.calls += 1
        raise BlockchainAPIError(
            provider="Etherscan",
            action="txlist",
            message="rate limit exceeded: Max rate limit reached",
        )


def test_an_etherscan_style_rate_limit_also_abandons_the_chain(db_session):
    """A 200-OK "Max rate limit reached" must trip the circuit breaker."""
    import asyncio

    harvester = TrainingDataHarvester(db_session, chains=["ethereum"])
    harvester.rate_limit_backoff = 0.0
    harvester.rate_limit_abort_threshold = 2
    harvester._apis["ethereum"] = _AlwaysEtherscanLimited()

    async def run():
        return await harvester._fetch_many(
            "ethereum", [f"0x{i:040x}" for i in range(20)]
        )

    results = asyncio.run(run())

    assert results == {}
    assert "ethereum" in harvester._aborted_chains
    assert harvester.stats.aborted_chains == ["ethereum"]
    assert harvester.stats.rate_limited >= 2
    # The chain stopped after the threshold, not after all 20 addresses.
    assert harvester._apis["ethereum"].calls < 20


def test_a_throttled_chain_is_abandoned_instead_of_stalling(db_session):
    """Consecutive 429s must not cost a backoff cycle per address."""
    import asyncio

    harvester = TrainingDataHarvester(db_session, chains=["bitcoin"])
    harvester.rate_limit_backoff = 0.0
    harvester.rate_limit_abort_threshold = 2
    harvester._apis["bitcoin"] = _AlwaysRateLimited()

    async def run():
        return await harvester._fetch_many(
            "bitcoin", [f"addr-{i}" for i in range(20)]
        )

    results = asyncio.run(run())

    assert results == {}
    assert "bitcoin" in harvester._aborted_chains
    assert harvester.stats.aborted_chains == ["bitcoin"]
    # The chain stopped after the threshold, not after all 20 addresses.
    assert harvester._apis["bitcoin"].calls < 20


# ---------------------------------------------------------------------------
# Matched control group
#
# The negatives have to be comparable to the positives on everything except
# the label, otherwise the model learns how the labels were sampled instead
# of anything to do with laundering. These tests pin down that gate.
# ---------------------------------------------------------------------------


def _txs(address: str, count: int, span_days: float, start=None) -> List[Transaction]:
    """A wallet history of ``count`` transactions spanning ``span_days``."""
    start = start or datetime(2024, 1, 1)
    step = (timedelta(days=span_days) / max(count - 1, 1))
    return [
        Transaction(
            tx_hash=f"{address}-{index}",
            from_address=address,
            to_address=f"peer-{address}-{index}",
            value=1.0,
            timestamp=start + step * index,
            block_number=1_000_000 + index,
            fee=0.001,
            confirmations=10,
            status="success",
            asset="ETH",
        )
        for index in range(count)
    ]


def test_the_profile_band_accepts_the_positives_and_rejects_a_busy_wallet():
    band = build_profile_band([(20, 400.0), (30, 500.0), (40, 600.0)])

    assert band.contains(30, 500.0)
    # A wallet whose whole history fits inside an hour is not comparable to
    # a dormant one.
    assert not band.contains(30, 0.05)
    # Nor is one with a wildly different transaction count.
    assert not band.contains(2, 500.0)


class _StubHarvester(TrainingDataHarvester):
    """Harvester with the network and the registry stubbed out."""

    def __init__(self, db, positives: Dict[str, List[Transaction]], negatives: Dict[str, List[Transaction]]):
        super().__init__(db, chains=["ethereum"], min_transactions=2)
        self._positives = positives
        self._negatives = negatives

    def candidate_positives(self, chain: str) -> List[str]:
        return list(self._positives)

    async def ambient_candidates(self, chain: str) -> List[str]:
        return list(self._negatives)

    async def _fetch_many(self, chain, addresses, limit=None, fail_stat=None):
        result = {}
        for address in addresses:
            txs = self._positives.get(address)
            if txs is None:
                txs = self._negatives.get(address)
            if txs is None:
                if fail_stat:
                    setattr(self.stats, fail_stat, getattr(self.stats, fail_stat) + 1)
                continue
            result[address] = txs
        return result


def test_a_negative_that_does_not_match_the_positive_profile_is_rejected(db_session):
    """The control group has to be comparable, not merely unsanctioned."""
    import asyncio

    positive = "0x" + "1" * 40
    matched = "0x" + "2" * 40
    mismatched = "0x" + "3" * 40

    harvester = _StubHarvester(
        db_session,
        positives={positive: _txs(positive, 20, 400.0)},
        negatives={
            matched: _txs(matched, 20, 400.0),
            mismatched: _txs(mismatched, 20, 0.05),
        },
    )

    wallets = asyncio.run(harvester.harvest_chain("ethereum"))
    negatives = [w for w in wallets if w.label == 0]

    assert [w.address for w in negatives] == [matched]
    assert harvester.stats.negatives_profile_mismatch == 1
    assert harvester.stats.negatives_kept == 1


def test_a_failed_positive_fetch_increments_the_counter(db_session):
    """A wallet that could not be fetched must not vanish silently."""
    import asyncio

    class _Failing(_StubHarvester):
        async def _fetch_many(self, chain, addresses, limit=None, fail_stat=None):
            if fail_stat == "positives_fetch_failed":
                setattr(self.stats, fail_stat, getattr(self.stats, fail_stat) + 1)
                return {}
            return await super()._fetch_many(
                chain, addresses, limit=limit, fail_stat=fail_stat
            )

    harvester = _Failing(
        db_session,
        positives={"0x" + "1" * 40: _txs("0x" + "1" * 40, 20, 400.0)},
        negatives={},
    )

    asyncio.run(harvester.harvest_chain("ethereum"))

    assert harvester.stats.positives_fetch_failed == 1


def test_a_failed_negative_fetch_increments_the_counter(db_session):
    import asyncio

    class _Failing(_StubHarvester):
        async def _fetch_many(self, chain, addresses, limit=None, fail_stat=None):
            if fail_stat == "negatives_fetch_failed":
                setattr(self.stats, fail_stat, getattr(self.stats, fail_stat) + 1)
                return {}
            return await super()._fetch_many(
                chain, addresses, limit=limit, fail_stat=fail_stat
            )

    harvester = _Failing(
        db_session,
        positives={"0x" + "1" * 40: _txs("0x" + "1" * 40, 20, 400.0)},
        negatives={"0x" + "2" * 40: _txs("0x" + "2" * 40, 20, 400.0)},
    )

    asyncio.run(harvester.harvest_chain("ethereum"))

    assert harvester.stats.negatives_fetch_failed == 1
    assert harvester.stats.negatives_kept == 0


def test_the_harvest_report_describes_the_profile_band(db_session):
    import asyncio

    from src.risk.dataset import build_dataset

    positive = "0x" + "1" * 40
    harvester = _StubHarvester(
        db_session,
        positives={positive: _txs(positive, 20, 400.0)},
        negatives={},
    )
    asyncio.run(harvester.harvest_chain("ethereum"))

    band = harvester.profile_bands["ethereum"].describe()
    assert band["sample_size"] == 1
    assert "transaction_count" in band
    assert "history_span_days" in band


def test_the_time_band_covers_the_period_the_positives_were_observed_in():
    band = build_time_band(
        [
            datetime(2019, 1, 1),
            datetime(2020, 6, 1),
            datetime(2022, 3, 1),
        ]
    )

    assert band.contains(datetime(2020, 1, 1))
    assert not band.contains(datetime(2023, 1, 1))
    assert not band.contains(datetime(2018, 1, 1))


def test_a_negative_observed_outside_the_positives_period_is_rejected(db_session):
    """A control from another period cannot be scored causally."""
    import asyncio

    first = "0x" + "1" * 40
    second = "0x" + "4" * 40
    old = "0x" + "2" * 40
    recent = "0x" + "3" * 40

    harvester = _StubHarvester(
        db_session,
        positives={
            first: _txs(first, 20, 400.0, start=datetime(2019, 1, 1)),
            second: _txs(second, 20, 400.0, start=datetime(2021, 1, 1)),
        },
        negatives={
            old: _txs(old, 20, 400.0, start=datetime(2019, 6, 1)),
            recent: _txs(recent, 20, 400.0, start=datetime(2026, 1, 1)),
        },
    )

    wallets = asyncio.run(harvester.harvest_chain("ethereum"))
    negatives = [w.address for w in wallets if w.label == 0]

    assert negatives == [old]
    assert harvester.stats.negatives_time_mismatch == 1
