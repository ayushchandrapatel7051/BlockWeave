"""Tests for the deterministic synthetic wallet generator.

The generator must label each sample with the *subject* wallet: the address
whose transaction history is being described. For the anomalous population the
subject is the laundering-like wallet itself (not one of its counterparties),
otherwise the directional features extracted downstream describe the wrong
entity.
"""
from datetime import datetime

import pytest

from src.risk.features import FeatureExtractor
from src.risk.synthetic_data import generate_dataset


def _dataset(n_normal=5, n_anomalous=4, seed=42):
    return generate_dataset(n_normal=n_normal, n_anomalous=n_anomalous, seed=seed)


def _anomalous_entries(n_normal=5, n_anomalous=4, seed=42):
    return [entry for entry in _dataset(n_normal, n_anomalous, seed)
            if entry[1] == "anomalous"]


def _normal_entries(n_normal=5, n_anomalous=4, seed=42):
    return [entry for entry in _dataset(n_normal, n_anomalous, seed)
            if entry[1] == "normal"]


# ---------------------------------------------------------------------------
# The subject of an anomalous wallet's transactions
# ---------------------------------------------------------------------------


def test_anomalous_wallet_address_is_present_on_every_transaction():
    """Every transaction of an anomalous wallet involves the labelled address."""
    entries = _anomalous_entries()
    assert entries, "generator produced no anomalous wallets"

    for wallet, _kind, txs in entries:
        assert txs
        for tx in txs:
            assert wallet in (tx.from_address, tx.to_address), (
                "transaction is not attributed to the anomalous wallet"
            )


def test_anomalous_wallet_is_the_address_shared_by_all_its_transactions():
    """The labelled address is the one present on *every* transaction.

    Before the fix the generator labelled the sample with an upstream
    counterparty, so the address common to all transactions was a different
    (unlabelled) address.
    """
    for wallet, _kind, txs in _anomalous_entries():
        address_sets = [
            {tx.from_address, tx.to_address} for tx in txs
        ]
        common = set.intersection(*address_sets)
        assert common == {wallet}, (
            "the address shared by all transactions must be the labelled "
            "anomalous wallet"
        )


def test_anomalous_transactions_are_not_attributed_to_a_counterparty_address():
    """The counterparties are on the other side, never the labelled wallet."""
    for wallet, _kind, txs in _anomalous_entries():
        counterparties = set()
        for tx in txs:
            if tx.from_address == wallet:
                counterparties.add(tx.to_address)
            else:
                counterparties.add(tx.from_address)
        assert counterparties, "anomalous wallet has no counterparties"
        assert wallet not in counterparties
        # Both sides of the funnel are present: an inbound burst and an
        # outbound pass-through, all seen from the wallet's point of view.
        assert any(tx.to_address == wallet for tx in txs), "no inbound transactions"
        assert any(tx.from_address == wallet for tx in txs), "no outbound transactions"


def test_anomalous_wallet_has_both_inflow_and_outflow_features():
    """Directional features must describe the anomalous wallet, not a peer."""
    extractor = FeatureExtractor()
    for wallet, _kind, txs in _anomalous_entries():
        wf = extractor.extract(wallet, "ethereum", txs)
        assert wf.largest_inflow_ratio > 0.0
        assert wf.largest_outflow_ratio > 0.0
        assert wf.in_out_ratio < 1.0


# ---------------------------------------------------------------------------
# The anomaly behaviour itself is preserved
# ---------------------------------------------------------------------------


def test_anomalous_wallet_keeps_bursty_pass_through_behaviour():
    """Structuring / high-velocity / pass-through pattern is unchanged."""
    for _wallet, _kind, txs in _anomalous_entries():
        # Burst volume: many transactions.
        assert len(txs) >= 20
        # High velocity: the whole history is squeezed into a short window.
        stamps = [tx.timestamp for tx in txs if isinstance(tx.timestamp, datetime)]
        assert stamps
        span = (max(stamps) - min(stamps)).total_seconds()
        assert span <= 24 * 3600, "anomalous wallet is no longer bursty"
        # Structuring: near-identical amounts.
        values = [tx.value for tx in txs]
        assert max(values) - min(values) <= 0.2 + 1e-9


# ---------------------------------------------------------------------------
# The benign population is untouched
# ---------------------------------------------------------------------------


def test_normal_wallet_behaviour_is_unchanged():
    """Normal wallets keep their original shape: few, spread-out transfers."""
    for wallet, _kind, txs in _normal_entries():
        assert 8 <= len(txs) <= 30
        for tx in txs:
            assert tx.from_address == wallet
            assert tx.to_address != wallet
        counterparties = {tx.to_address for tx in txs}
        assert 2 <= len(counterparties) <= 5
        stamps = [tx.timestamp for tx in txs if isinstance(tx.timestamp, datetime)]
        # Spread over weeks, not hours.
        assert (max(stamps) - min(stamps)).total_seconds() >= 24 * 3600


def test_normal_and_anomalous_addresses_are_disjoint_and_unique():
    dataset = _dataset()
    wallets = [wallet for wallet, _kind, _txs in dataset]
    assert len(wallets) == len(set(wallets))


def test_dataset_is_deterministic_for_a_seed():
    first = _dataset(seed=99)
    second = _dataset(seed=99)
    assert [w for w, _k, _t in first] == [w for w, _k, _t in second]
    assert [[tx.tx_hash for tx in t] for _w, _k, t in first] == [
        [tx.tx_hash for tx in t] for _w, _k, t in second
    ]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__]))
