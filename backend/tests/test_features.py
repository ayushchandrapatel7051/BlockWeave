"""Unit tests for behavioral feature extraction (src.risk.features)."""
from __future__ import annotations

import math
from datetime import timedelta

import pytest

from src.risk.features import (
    FeatureExtractor,
    GraphFeatures,
    MODEL_FEATURES,
    WalletFeatures,
    normalize_address,
)

WALLET = "0xWALLET"


def _finite(wf: WalletFeatures) -> None:
    """Assert no model feature is NaN or infinite."""
    for name, value in wf.raw_feature_dict().items():
        assert math.isfinite(value), f"{name} is not finite: {value}"


def test_normalize_address():
    assert normalize_address("  0xABCdef ") == "0xabcdef"
    assert normalize_address(None) == ""
    assert normalize_address("") == ""


def test_empty_transaction_list():
    wf = FeatureExtractor().extract(WALLET, "ethereum", [])
    assert wf.transaction_count == 0
    assert wf.total_volume == 0.0
    assert wf.sufficient_history is False
    assert wf.data_completeness == 0.0
    assert wf.in_out_ratio == 0.5  # neutral default
    assert set(wf.incomplete_features) == set(MODEL_FEATURES)
    _finite(wf)


def test_none_transactions():
    wf = FeatureExtractor().extract(WALLET, "ethereum", None)
    assert wf.transaction_count == 0
    _finite(wf)


def test_single_transaction(make_tx, base_time):
    tx = make_tx("0xCP", WALLET, 1.0, base_time)
    wf = FeatureExtractor().extract(WALLET, "ethereum", [tx])
    assert wf.transaction_count == 1
    assert wf.std_tx_value == 0.0            # convention: 1 tx => std 0
    assert wf.active_days == 1
    assert wf.wallet_age_days == 0.0
    assert wf.avg_time_between_tx == 0.0
    assert wf.tx_velocity_per_hour == 0.0
    assert wf.repeated_amount_ratio == 0.0
    assert wf.rapid_pass_through_ratio == 0.0
    assert wf.burst_frequency == 0.0
    _finite(wf)


def test_only_incoming(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time),
        make_tx("0xB", WALLET, 2.0, base_time + timedelta(hours=1)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.in_out_ratio == 1.0            # all inflow
    assert wf.largest_inflow_ratio == pytest.approx(2.0 / 3.0)
    assert wf.largest_outflow_ratio == 0.0   # no outflow, safe
    assert wf.unique_counterparties == 2
    assert wf.rapid_pass_through_ratio == 0.0
    _finite(wf)


def test_only_outgoing(make_tx, base_time):
    txs = [
        make_tx(WALLET, "0xA", 1.0, base_time),
        make_tx(WALLET, "0xB", 3.0, base_time + timedelta(hours=1)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.in_out_ratio == 0.0            # all outflow
    assert wf.largest_outflow_ratio == pytest.approx(3.0 / 4.0)
    assert wf.largest_inflow_ratio == 0.0
    assert wf.unique_counterparties == 2
    _finite(wf)


def test_mixed_transactions(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 5.0, base_time),
        make_tx(WALLET, "0xB", 2.0, base_time + timedelta(hours=2)),
        make_tx("0xC", WALLET, 3.0, base_time + timedelta(hours=4)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    # inflow 8, outflow 2 => inflow share 0.8
    assert wf.in_out_ratio == pytest.approx(8.0 / 10.0)
    assert wf.transaction_count == 3
    assert 0.0 <= wf.in_out_ratio <= 1.0
    _finite(wf)


def test_repeated_amounts(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time),
        make_tx("0xB", WALLET, 1.0, base_time + timedelta(hours=1)),
        make_tx("0xC", WALLET, 1.0, base_time + timedelta(hours=2)),
        make_tx("0xD", WALLET, 7.7, base_time + timedelta(hours=3)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    # three of four share the value 1.0
    assert wf.repeated_amount_ratio == pytest.approx(3.0 / 4.0)
    _finite(wf)


def test_varied_amounts_no_repeats(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.1, base_time),
        make_tx("0xB", WALLET, 2.2, base_time + timedelta(hours=1)),
        make_tx("0xC", WALLET, 3.3, base_time + timedelta(hours=2)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.repeated_amount_ratio == 0.0
    _finite(wf)


def test_duplicate_counterparties(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time),
        make_tx("0xA", WALLET, 1.0, base_time + timedelta(hours=1)),
        make_tx(WALLET, "0xA", 1.0, base_time + timedelta(hours=2)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.unique_counterparties == 1     # 0xA counted once
    _finite(wf)


def test_unknown_sentinel_not_counted_as_counterparty(make_tx, base_time):
    # M1: the blockchain API layer emits "unknown" when it cannot resolve an
    # address (see bitcoin.py / tron.py). Many "unknown" counterparties must
    # NOT collapse into a single fake counterparty, nor be counted at all.
    txs = [
        make_tx("unknown", WALLET, 1.0, base_time),
        make_tx("unknown", WALLET, 2.0, base_time + timedelta(hours=1)),
        make_tx(WALLET, "UNKNOWN", 1.0, base_time + timedelta(hours=2)),
        make_tx("0xREAL", WALLET, 1.0, base_time + timedelta(hours=3)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    # Only the single real counterparty is counted; "unknown"/"UNKNOWN" ignored.
    assert wf.unique_counterparties == 1
    # Direction/volume still account for the "unknown" transactions.
    assert wf.transaction_count == 4
    _finite(wf)


def test_empty_string_addresses_not_counted(make_tx, base_time):
    txs = [
        make_tx("", WALLET, 1.0, base_time),
        make_tx(WALLET, "", 1.0, base_time + timedelta(hours=1)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.unique_counterparties == 0
    _finite(wf)


def test_multiple_days(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time),
        make_tx("0xB", WALLET, 1.0, base_time + timedelta(days=1)),
        make_tx("0xC", WALLET, 1.0, base_time + timedelta(days=3)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.active_days == 3
    assert wf.wallet_age_days == pytest.approx(3.0)
    _finite(wf)


def test_bursty_transactions(make_tx, base_time):
    # Five transactions all within a couple of minutes => high burst freq.
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time + timedelta(seconds=30 * i))
        for i in range(5)
    ]
    wf = FeatureExtractor(burst_window_seconds=3600).extract(
        WALLET, "ethereum", txs
    )
    assert wf.burst_frequency == 1.0
    assert wf.tx_velocity_per_hour > 0.0
    _finite(wf)


def test_non_bursty_spread_out(make_tx, base_time):
    # Transactions days apart => burst window (1h) never catches a neighbour.
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time + timedelta(days=i))
        for i in range(4)
    ]
    wf = FeatureExtractor(burst_window_seconds=3600).extract(
        WALLET, "ethereum", txs
    )
    assert wf.burst_frequency == 0.0
    _finite(wf)


def test_rapid_pass_through(make_tx, base_time):
    # Inflow then an equal outflow 10 minutes later => full pass-through.
    txs = [
        make_tx("0xA", WALLET, 10.0, base_time),
        make_tx(WALLET, "0xB", 10.0, base_time + timedelta(minutes=10)),
    ]
    wf = FeatureExtractor(rapid_passthrough_window_seconds=3600).extract(
        WALLET, "ethereum", txs
    )
    assert wf.rapid_pass_through_ratio == pytest.approx(1.0)
    _finite(wf)


def test_no_rapid_pass_through_when_slow(make_tx, base_time):
    # Outflow long after inflow (beyond window) => no pass-through.
    txs = [
        make_tx("0xA", WALLET, 10.0, base_time),
        make_tx(WALLET, "0xB", 10.0, base_time + timedelta(days=5)),
    ]
    wf = FeatureExtractor(rapid_passthrough_window_seconds=3600).extract(
        WALLET, "ethereum", txs
    )
    assert wf.rapid_pass_through_ratio == 0.0
    _finite(wf)


def test_zero_values(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 0.0, base_time),
        make_tx(WALLET, "0xB", 0.0, base_time + timedelta(hours=1)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.total_volume == 0.0
    assert wf.in_out_ratio == 0.5            # zero flow => neutral
    assert wf.largest_inflow_ratio == 0.0
    assert wf.largest_outflow_ratio == 0.0
    _finite(wf)


def test_missing_timestamps(make_tx):
    # Model permits timestamp=None; temporal features must stay finite.
    txs = [
        make_tx("0xA", WALLET, 1.0, None),
        make_tx("0xB", WALLET, 2.0, None),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.active_days == 0
    assert wf.wallet_age_days == 0.0
    assert wf.avg_time_between_tx == 0.0
    assert wf.tx_velocity_per_hour == 0.0
    assert wf.burst_frequency == 0.0
    _finite(wf)


def test_invalid_value_is_safe(make_tx, base_time):
    tx = make_tx("0xA", WALLET, float("nan"), base_time)
    wf = FeatureExtractor().extract(WALLET, "ethereum", [tx])
    _finite(wf)
    assert wf.total_volume == 0.0


def test_graph_features_optional_and_none_by_default(make_tx, base_time):
    tx = make_tx("0xA", WALLET, 1.0, base_time)
    wf = FeatureExtractor().extract(WALLET, "ethereum", [tx])
    assert wf.graph is None                  # not computed in this phase


def test_graph_features_attach_when_provided(make_tx, base_time):
    gf = GraphFeatures(in_degree=3, out_degree=1)
    tx = make_tx("0xA", WALLET, 1.0, base_time)
    wf = FeatureExtractor().extract(WALLET, "ethereum", [tx], graph_features=gf)
    assert wf.graph is gf
    assert wf.graph.is_available() is True
    # Unset graph fields remain None (not 0) — "unavailable" vs "measured 0".
    assert wf.graph.risky_neighbor_count is None


def test_graph_features_all_none_not_available():
    assert GraphFeatures().is_available() is False


def test_sufficient_history_threshold(make_tx, base_time):
    txs = [
        make_tx("0xA", WALLET, 1.0, base_time + timedelta(hours=i))
        for i in range(6)
    ]
    wf = FeatureExtractor(min_transactions=5).extract(WALLET, "ethereum", txs)
    assert wf.sufficient_history is True

    wf_small = FeatureExtractor(min_transactions=5).extract(
        WALLET, "ethereum", txs[:2]
    )
    assert wf_small.sufficient_history is False


def test_model_vector_order_and_length(make_tx, base_time):
    tx = make_tx("0xA", WALLET, 1.0, base_time)
    wf = FeatureExtractor().extract(WALLET, "ethereum", [tx])
    vec = wf.model_vector()
    assert len(vec) == len(MODEL_FEATURES)
    assert all(math.isfinite(v) for v in vec)


def test_model_features_are_the_final_sixteen():
    # Phase 3: largest_outflow_ratio was removed from the ML vector.
    assert len(MODEL_FEATURES) == 16
    assert "largest_outflow_ratio" not in MODEL_FEATURES
    expected = [
        "transaction_count",
        "total_volume",
        "avg_tx_value",
        "median_tx_value",
        "std_tx_value",
        "max_tx_value",
        "active_days",
        "wallet_age_days",
        "avg_time_between_tx",
        "tx_velocity_per_hour",
        "burst_frequency",
        "in_out_ratio",
        "largest_inflow_ratio",
        "repeated_amount_ratio",
        "rapid_pass_through_ratio",
        "unique_counterparties",
    ]
    assert list(MODEL_FEATURES) == expected


def test_largest_outflow_ratio_still_computed_but_not_a_model_feature(make_tx, base_time):
    # The underlying value is retained for reporting, just not fed to the model.
    txs = [
        make_tx(WALLET, "0xA", 1.0, base_time),
        make_tx(WALLET, "0xB", 3.0, base_time + timedelta(hours=1)),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.largest_outflow_ratio == pytest.approx(3.0 / 4.0)   # still computed
    assert "largest_outflow_ratio" not in wf.raw_feature_dict()   # not a model feature
    assert "largest_outflow_ratio" not in wf.incomplete_features  # not tracked as ML

