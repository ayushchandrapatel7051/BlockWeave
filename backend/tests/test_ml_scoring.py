"""Unit tests for the behavioral Isolation Forest (src.risk.ml_scoring)."""
from __future__ import annotations

import math
from datetime import timedelta

import pytest

from src.risk.features import (
    EVIDENCE_BEHAVIORAL,
    EVIDENCE_LIMITED,
    MODEL_FEATURES,
    FeatureExtractor,
)
from src.risk.ml_scoring import MLAnomalyDetector, RiskPrediction
from src.risk.synthetic_data import generate_dataset

WALLET = "0xWALLET"


@pytest.fixture()
def model_path(tmp_path):
    return str(tmp_path / "anomaly_test.joblib")


@pytest.fixture()
def trained_detector(model_path):
    """Train a detector on synthetic data, saved under a temp path."""
    extractor = FeatureExtractor()
    dataset = generate_dataset(n_normal=50, n_anomalous=5, seed=7)
    rows = [extractor.extract(w, "ethereum", txs) for w, _, txs in dataset]
    det = MLAnomalyDetector(model_path=model_path, auto_load=False)
    det.train(rows, save=True)
    return det


def test_training_produces_ready_model(trained_detector):
    assert trained_detector.is_ready is True


def test_training_empty_raises(model_path):
    det = MLAnomalyDetector(model_path=model_path, auto_load=False)
    with pytest.raises(ValueError):
        det.train([], save=False)


def test_model_persistence_creates_file(trained_detector, model_path):
    import os
    assert os.path.exists(model_path)


def test_model_reload(trained_detector, model_path):
    reloaded = MLAnomalyDetector(model_path=model_path, auto_load=True)
    assert reloaded.is_ready is True


def test_prediction_returns_structure(trained_detector, make_tx, base_time):
    txs = [
        make_tx("0xCP", WALLET, 1.0, base_time + timedelta(hours=6 * i))
        for i in range(10)
    ]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    assert isinstance(pred, RiskPrediction)
    assert isinstance(pred.anomaly_score, float)
    assert isinstance(pred.is_anomalous, bool)
    assert isinstance(pred.findings, list)


def test_score_in_range(trained_detector, make_tx, base_time):
    txs = [
        make_tx("0xCP", WALLET, 1.0, base_time + timedelta(hours=6 * i))
        for i in range(10)
    ]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    assert 0.0 <= pred.anomaly_score <= 100.0
    assert math.isfinite(pred.anomaly_score)


def test_no_model_available_is_graceful(model_path, make_tx, base_time):
    det = MLAnomalyDetector(model_path=model_path, auto_load=False)
    assert det.is_ready is False
    txs = [
        make_tx("0xCP", WALLET, 1.0, base_time + timedelta(hours=i))
        for i in range(10)
    ]
    pred = det.predict_risk(WALLET, "ethereum", txs)
    assert pred.model_available is False
    assert pred.anomaly_score == 0.0
    assert pred.is_anomalous is False
    assert pred.evidence_quality == EVIDENCE_LIMITED


def test_insufficient_history_flagged(trained_detector, make_tx, base_time):
    # One transaction => below the min-history threshold.
    txs = [make_tx("0xCP", WALLET, 1.0, base_time)]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    assert pred.sufficient_history is False
    assert pred.is_anomalous is False        # thin data can't be "anomalous"
    assert pred.evidence_quality == EVIDENCE_LIMITED
    assert pred.findings == []
    assert 0.0 <= pred.anomaly_score <= 100.0


def test_sufficient_history_uses_behavioral_evidence(
    trained_detector, make_tx, base_time
):
    txs = [
        make_tx("0xCP", WALLET, 1.0, base_time + timedelta(hours=6 * i))
        for i in range(10)
    ]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    assert pred.sufficient_history is True
    assert pred.evidence_quality == EVIDENCE_BEHAVIORAL


def test_empty_and_zero_inputs_no_nan(trained_detector):
    pred = trained_detector.predict_risk(WALLET, "ethereum", [])
    assert math.isfinite(pred.anomaly_score)
    assert 0.0 <= pred.anomaly_score <= 100.0


def test_division_by_zero_safety(trained_detector, make_tx, base_time):
    # All-zero-value transactions at the same instant.
    txs = [make_tx("0xCP", WALLET, 0.0, base_time) for _ in range(6)]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    assert math.isfinite(pred.anomaly_score)
    assert 0.0 <= pred.anomaly_score <= 100.0


def test_anomalous_scores_higher_than_normal(trained_detector):
    """Synthetic anomalous wallets should, on average, score higher."""
    extractor = FeatureExtractor()
    dataset = generate_dataset(n_normal=30, n_anomalous=5, seed=123)
    normal_scores, anom_scores = [], []
    for wallet, kind, txs in dataset:
        pred = trained_detector.predict_risk(wallet, "ethereum", txs)
        (anom_scores if kind == "anomalous" else normal_scores).append(
            pred.anomaly_score
        )
    normal_avg = sum(normal_scores) / len(normal_scores)
    anom_avg = sum(anom_scores) / len(anom_scores)
    assert anom_avg > normal_avg


def test_feature_schema_mismatch_refuses_load(trained_detector, model_path):
    import joblib

    bundle = joblib.load(model_path)
    bundle["feature_names"] = ["only_one_feature"]
    joblib.dump(bundle, model_path)

    det = MLAnomalyDetector(model_path=model_path, auto_load=False)
    assert det.load() is False
    assert det.is_ready is False


# ---------------------------------------------------------------------------
# Phase 3: model trains on exactly the final 16 features
# ---------------------------------------------------------------------------
def test_model_trained_on_sixteen_features(trained_detector, model_path):
    import joblib

    bundle = joblib.load(model_path)
    assert len(bundle["feature_names"]) == 16
    assert "largest_outflow_ratio" not in bundle["feature_names"]
    assert bundle["feature_names"] == list(MODEL_FEATURES)
    # persisted preprocessing parameters travel with the model
    assert bundle["feature_means"].shape[0] == 16
    assert bundle["feature_stds"].shape[0] == 16
    assert bundle["raw_means"].shape[0] == 16


def test_reload_produces_identical_prediction(trained_detector, model_path, make_tx, base_time):
    txs = [
        make_tx("0xCP", WALLET, 1.0 + 0.1 * i, base_time + timedelta(hours=6 * i))
        for i in range(12)
    ]
    before = trained_detector.predict_risk(WALLET, "ethereum", txs)
    reloaded = MLAnomalyDetector(model_path=model_path, auto_load=True)
    after = reloaded.predict_risk(WALLET, "ethereum", txs)
    assert after.anomaly_score == pytest.approx(before.anomaly_score, abs=1e-9)
    assert after.is_anomalous == before.is_anomalous
    assert after.findings == before.findings


# ---------------------------------------------------------------------------
# Phase 3: representative wallet-shape scenarios (all must stay finite, 0-100)
# ---------------------------------------------------------------------------
def _assert_sane(pred: RiskPrediction):
    assert math.isfinite(pred.anomaly_score)
    assert 0.0 <= pred.anomaly_score <= 100.0
    assert isinstance(pred.is_anomalous, bool)


def test_zero_value_heavy_wallet(trained_detector, make_tx, base_time):
    # ~60% zero-value txs (contract/token-style), rest small transfers.
    txs = []
    for i in range(20):
        val = 0.0 if i % 5 < 3 else 0.25
        incoming = i % 2 == 0
        frm, to = ("0xCP", WALLET) if incoming else (WALLET, "0xCP")
        txs.append(make_tx(frm, to, val, base_time + timedelta(hours=i)))
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    _assert_sane(pred)


def test_receive_only_wallet(trained_detector, make_tx, base_time):
    # No outflow at all — the removed feature used to be unavailable here.
    txs = [
        make_tx("0xCP%d" % (i % 4), WALLET, 1.0 + i, base_time + timedelta(days=i))
        for i in range(8)
    ]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    _assert_sane(pred)
    assert pred.sufficient_history is True


def test_active_high_volume_wallet(trained_detector, make_tx, base_time):
    # Many transactions, large values, frequent activity.
    txs = []
    for i in range(250):
        incoming = i % 2 == 0
        frm, to = ("0xCP%d" % (i % 30), WALLET) if incoming else (WALLET, "0xCP%d" % (i % 30))
        txs.append(make_tx(frm, to, 500.0 + i, base_time + timedelta(minutes=3 * i)))
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    _assert_sane(pred)


def test_insufficient_history_not_strong_anomaly(trained_detector, make_tx, base_time):
    # 2 transactions: below the min-history bar -> must not be a confident anomaly.
    txs = [
        make_tx("0xCP", WALLET, 1.0, base_time),
        make_tx(WALLET, "0xCP", 1.0, base_time + timedelta(hours=1)),
    ]
    pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
    _assert_sane(pred)
    assert pred.sufficient_history is False
    assert pred.is_anomalous is False
    assert pred.evidence_quality == EVIDENCE_LIMITED
    assert pred.findings == []


def test_no_nan_or_inf_reaches_model_across_scenarios(trained_detector, make_tx, base_time):
    scenarios = [
        [],  # empty
        [make_tx("0xCP", WALLET, 0.0, base_time)],  # single zero-value
        [make_tx("0xCP", WALLET, float("nan"), base_time),  # bad value
         make_tx("0xCP", WALLET, float("inf"), base_time + timedelta(hours=1))],
        [make_tx("0xCP", WALLET, 1.0, None) for _ in range(6)],  # missing timestamps
    ]
    for txs in scenarios:
        pred = trained_detector.predict_risk(WALLET, "ethereum", txs)
        _assert_sane(pred)

