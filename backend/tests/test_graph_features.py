"""Tests for graph feature extraction."""
from datetime import datetime, timedelta

import pytest

from src.blockchain.base import Transaction
from src.risk.features import (
    PROXIMITY_GRAPH_FEATURES,
    STRUCTURAL_GRAPH_FEATURES,
    GraphFeatures,
)
from src.risk.graph_features import GraphFeatureBuilder

WALLET = "0xwallet"
BASE = datetime(2026, 1, 1, 12, 0, 0)


def _tx(frm, to, value, minutes=0):
    return Transaction(
        tx_hash="0xhash",
        from_address=frm,
        to_address=to,
        value=value,
        timestamp=BASE + timedelta(minutes=minutes),
        block_number=1,
        fee=0.001,
        confirmations=10,
        status="confirmed",
    )


def _builder(sanctioned=None):
    # A pre-loaded sanctioned set avoids any database dependency.
    return GraphFeatureBuilder(db=None, sanctioned_addresses=sanctioned or [])


def test_in_and_out_degree_count_distinct_counterparties():
    txs = [
        _tx("0xa", WALLET, 1.0, 0),
        _tx("0xa", WALLET, 2.0, 1),   # same counterparty, still one in-edge
        _tx("0xb", WALLET, 3.0, 2),
        _tx(WALLET, "0xc", 4.0, 3),
    ]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.in_degree == 2
    assert graph.out_degree == 1


def test_self_transfers_are_ignored():
    txs = [_tx(WALLET, WALLET, 5.0, 0)]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.in_degree == 0
    assert graph.out_degree == 0


def test_concentration_is_herfindahl_index():
    # Two counterparties with equal volume -> HHI = 0.5.
    txs = [
        _tx("0xa", WALLET, 1.0, 0),
        _tx("0xb", WALLET, 1.0, 1),
    ]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.counterparty_concentration == pytest.approx(0.5)
    assert graph.largest_counterparty_volume_ratio == pytest.approx(0.5)


def test_reciprocity_ratio_counts_bidirectional_counterparties():
    txs = [
        _tx("0xa", WALLET, 1.0, 0),
        _tx(WALLET, "0xa", 1.0, 1),   # bidirectional
        _tx(WALLET, "0xb", 1.0, 2),   # outbound only
    ]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.reciprocity_ratio == pytest.approx(0.5)


def test_fan_in_fan_out_is_capped():
    txs = [_tx(f"0x{i}", WALLET, 1.0, i) for i in range(20)]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.fan_in_fan_out_ratio == 10.0  # capped, not infinity


def test_risky_neighbour_count_and_volume_ratio():
    txs = [
        _tx("0xbad", WALLET, 3.0, 0),
        _tx("0xgood", WALLET, 1.0, 1),
    ]
    graph = _builder(sanctioned=["0xbad"]).build(WALLET, "ethereum", txs)
    assert graph.risky_neighbor_count == 1
    assert graph.risky_volume_ratio == pytest.approx(0.75)


def test_min_hop_to_risky_uses_supplied_traversal():
    txs = [_tx("0xmid", WALLET, 1.0, 0)]
    graph = _builder(sanctioned=["0xfar"]).build(
        WALLET,
        "ethereum",
        txs,
        hop_map={"0xmid": 1, "0xfar": 3},
    )
    assert graph.min_hop_to_risky_address == 3
    assert graph.two_hop_unique_addresses == 1  # only 0xmid is within two hops


def test_min_hop_to_risky_defaults_to_one_for_direct_counterparty():
    txs = [_tx("0xbad", WALLET, 1.0, 0)]
    graph = _builder(sanctioned=["0xbad"]).build(WALLET, "ethereum", txs)
    assert graph.min_hop_to_risky_address == 1


def test_min_hop_to_risky_is_none_when_nothing_known():
    txs = [_tx("0xgood", WALLET, 1.0, 0)]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.min_hop_to_risky_address is None


def test_empty_history_still_produces_a_record():
    graph = _builder().build(WALLET, "ethereum", [])
    assert graph.in_degree == 0
    assert graph.out_degree == 0
    assert graph.is_available() is True  # measured zeros, not missing


def test_graph_features_have_no_overlap_between_families():
    assert not set(STRUCTURAL_GRAPH_FEATURES) & set(PROXIMITY_GRAPH_FEATURES)


def test_structural_and_proximity_dicts_partition_the_fields():
    graph = GraphFeatures(in_degree=1, risky_neighbor_count=2)
    structural = graph.structural_dict()
    proximity = graph.proximity_dict()
    assert structural["in_degree"] == 1
    assert proximity["risky_neighbor_count"] == 2
    assert "risky_neighbor_count" not in structural
    assert "in_degree" not in proximity


def test_negative_values_are_treated_as_zero():
    txs = [_tx("0xa", WALLET, -5.0, 0)]
    graph = _builder().build(WALLET, "ethereum", txs)
    assert graph.largest_counterparty_volume_ratio == 0.0
