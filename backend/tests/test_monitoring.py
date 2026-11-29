"""Tests for population drift monitoring of the served risk model."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np
import pytest

from src.risk.diagnostics import ks_statistic
from src.risk.features import FeatureExtractor, GraphFeatures
from src.risk.monitoring import (
    DriftMonitor,
    DriftReport,
    population_stability_index,
    score_distribution_ks,
)
from src.risk.supervised import SupervisedRiskModel, TrainingSample
from src.risk.synthetic_data import generate_dataset

BASE = datetime(2026, 1, 1, 12, 0, 0)


def _reference(size: int = 1000) -> np.ndarray:
    """A deterministic uniform reference population."""
    return np.linspace(0.0, 1.0, size)


def _shifted(reference: np.ndarray, shift: float) -> np.ndarray:
    """The reference population translated by ``shift``."""
    return reference + shift


def _samples(n_normal: int = 30, n_anomalous: int = 12, seed: int = 3):
    """Labelled samples, built the same way as the supervised test suite."""
    extractor = FeatureExtractor()
    samples = []
    for index, (wallet, kind, txs) in enumerate(
        generate_dataset(n_normal=n_normal, n_anomalous=n_anomalous, seed=seed)
    ):
        graph = GraphFeatures(
            in_degree=3, out_degree=2, counterparty_concentration=0.4
        )
        features = extractor.extract(wallet, "ethereum", txs, graph_features=graph)
        samples.append(
            TrainingSample(
                wallet_address=wallet,
                chain="ethereum",
                label=1 if kind == "anomalous" else 0,
                first_seen=BASE + timedelta(days=index),
                last_seen=BASE + timedelta(days=index + 10),
                features=features,
                label_source="synthetic",
            )
        )
    return samples


# ---------------------------------------------------------------------------
# Population Stability Index
# ---------------------------------------------------------------------------


def test_psi_is_zero_for_identical_distributions():
    reference = _reference()
    assert population_stability_index(reference, reference) == pytest.approx(0.0)
    assert population_stability_index(reference, list(reference)) == pytest.approx(0.0)


def test_psi_is_small_for_an_independent_draw_of_the_same_population():
    """Sampling noise alone must not look like drift."""
    reference = _reference()
    rng = np.random.default_rng(0)
    current = rng.uniform(0.0, 1.0, 1000)
    assert population_stability_index(reference, current) < 0.05


def test_psi_is_larger_for_a_shifted_distribution():
    reference = _reference()
    psi = population_stability_index(reference, _shifted(reference, 0.08))
    assert psi > 0.1


def test_psi_grows_with_the_magnitude_of_the_shift():
    reference = _reference()
    previous = -1.0
    for shift in (0.01, 0.02, 0.03, 0.05, 0.08, 0.10):
        psi = population_stability_index(reference, _shifted(reference, shift))
        assert psi > previous
        previous = psi


def test_psi_never_drops_current_values_outside_the_reference_range():
    """Values beyond the reference range must be counted, not discarded.

    If they were dropped, a population that has moved past the edge of the
    training range — the most obvious form of drift there is — would look
    identical to the reference.
    """
    reference = _reference()
    beyond = np.linspace(1.0, 2.0, 1000)
    psi = population_stability_index(reference, beyond)
    assert psi > 1.0
    assert np.isfinite(psi)


def test_psi_of_an_empty_input_is_zero():
    reference = _reference()
    assert population_stability_index(reference, []) == 0.0
    assert population_stability_index([], reference) == 0.0
    assert population_stability_index([], []) == 0.0


def test_psi_is_defined_for_a_constant_reference():
    """A tied reference has no internal bins; the statistic must not blow up."""
    reference = np.full(100, 0.5)
    current = np.linspace(0.0, 1.0, 100)
    psi = population_stability_index(reference, current)
    assert np.isfinite(psi)
    assert psi >= 0.0


# ---------------------------------------------------------------------------
# KS
# ---------------------------------------------------------------------------


def test_score_distribution_ks_matches_the_diagnostics_helper():
    rng = np.random.default_rng(5)
    a = rng.normal(0.0, 1.0, 200)
    b = rng.normal(0.4, 1.0, 200)
    assert score_distribution_ks(a, b) == pytest.approx(ks_statistic(a, b))
    assert score_distribution_ks([], b) == pytest.approx(ks_statistic([], b))


# ---------------------------------------------------------------------------
# DriftMonitor
# ---------------------------------------------------------------------------


def test_monitor_reports_ok_for_an_unchanged_population():
    reference = _reference()
    monitor = DriftMonitor(reference)
    report = monitor.check(reference)
    assert report.status == "ok"
    assert report.flags == []
    assert report.psi == pytest.approx(0.0)
    assert report.ks == pytest.approx(0.0)


def test_monitor_warns_on_a_moderate_shift():
    reference = _reference()
    monitor = DriftMonitor(reference)
    report = monitor.check(_shifted(reference, 0.08))
    assert report.status == "warning"
    assert report.psi >= report.psi_threshold
    assert report.psi < report.psi_alert_threshold


def test_monitor_alerts_on_a_heavy_shift():
    reference = _reference()
    monitor = DriftMonitor(reference)
    report = monitor.check(np.linspace(1.0, 2.0, 1000))
    assert report.status == "alert"
    assert report.psi >= report.psi_alert_threshold
    assert report.ks >= report.ks_alert_threshold


def test_flags_name_the_metric_that_tripped():
    reference = _reference()
    monitor = DriftMonitor(reference)

    psi_only = monitor.check(_shifted(reference, 0.08))
    assert psi_only.flags == ["psi_above_warning_threshold"]

    both = monitor.check(np.linspace(1.0, 2.0, 1000))
    assert "psi_above_alert_threshold" in both.flags
    assert "ks_above_alert_threshold" in both.flags


def test_flags_name_the_ks_metric_when_only_ks_trips():
    """The two statistics are not interchangeable; KS catches tail shifts."""
    reference = _reference()
    monitor = DriftMonitor(
        reference, psi_warning=0.5, psi_alert=0.9, ks_warning=0.05, ks_alert=0.15
    )
    report = monitor.check(_shifted(reference, 0.05))
    assert report.flags == ["ks_above_warning_threshold"]
    assert report.status == "warning"


def test_monitor_handles_an_empty_current_batch():
    reference = _reference()
    monitor = DriftMonitor(reference)
    report = monitor.check([])
    assert report.status == "ok"
    assert report.note
    assert report.n_current == 0
    assert report.n_reference == len(reference)


def test_monitor_handles_a_single_current_value():
    monitor = DriftMonitor(_reference())
    report = monitor.check([0.5])
    assert report.status == "ok"
    assert report.note
    assert report.n_current == 1


def test_monitor_handles_constant_current_values():
    monitor = DriftMonitor(_reference())
    report = monitor.check([0.5] * 50)
    assert report.status == "ok"
    assert report.note


def test_monitor_handles_a_degenerate_reference():
    monitor = DriftMonitor(np.full(100, 0.5))
    report = monitor.check(_reference())
    assert report.status == "ok"
    assert report.note


def test_report_is_json_serialisable_and_complete():
    monitor = DriftMonitor(_reference())
    report = monitor.check(_shifted(_reference(), 0.08))
    assert isinstance(report, DriftReport)
    payload = report.to_dict()
    assert payload["status"] in {"ok", "warning", "alert"}
    for key in (
        "psi",
        "ks",
        "n_reference",
        "n_current",
        "psi_threshold",
        "ks_threshold",
        "flags",
        "message",
        "reference_quantiles",
        "current_quantiles",
    ):
        assert key in payload
    assert isinstance(payload["message"], str) and payload["message"]
    assert len(payload["reference_quantiles"]) == 11
    assert len(payload["current_quantiles"]) == 11
    json.dumps(payload)  # must not raise


def test_from_reference_quantiles_round_trips_a_monitor():
    reference = _reference()
    monitor = DriftMonitor(reference)
    rebuilt = DriftMonitor.from_reference_quantiles(monitor.reference_quantiles)

    assert len(rebuilt.reference_quantiles) == len(monitor.reference_quantiles)
    assert rebuilt.reference_quantiles == pytest.approx(
        monitor.reference_quantiles
    )

    unchanged = rebuilt.check(reference)
    assert unchanged.status == "ok"

    shifted = rebuilt.check(np.linspace(1.0, 2.0, 1000))
    assert shifted.status == "alert"


def test_from_reference_quantiles_rejects_an_empty_grid():
    with pytest.raises(ValueError):
        DriftMonitor.from_reference_quantiles([])


# ---------------------------------------------------------------------------
# The model artifact carries the reference distribution
# ---------------------------------------------------------------------------


def test_trained_model_persists_and_reloads_the_score_reference(tmp_path):
    path = str(tmp_path / "model.joblib")
    model = SupervisedRiskModel(model_path=path)
    model.train(_samples(), save=True)

    assert model.score_reference is not None
    assert len(model.score_reference) == 100
    assert np.all(np.diff(model.score_reference) >= 0)

    reloaded = SupervisedRiskModel(model_path=path)
    assert reloaded.load() is True
    assert reloaded.score_reference is not None
    assert reloaded.score_reference == pytest.approx(model.score_reference)


def test_a_bundle_without_a_score_reference_still_loads(tmp_path):
    """An artifact written before drift monitoring existed must still serve."""
    import joblib

    path = str(tmp_path / "model.joblib")
    model = SupervisedRiskModel(model_path=path)
    model.train(_samples(), save=True)

    bundle = joblib.load(path)
    bundle.pop("score_reference", None)
    bundle["version"] = 2
    joblib.dump(bundle, path)

    reloaded = SupervisedRiskModel(model_path=path)
    assert reloaded.load() is True
    assert reloaded.is_ready is True
    assert reloaded.score_reference is None
