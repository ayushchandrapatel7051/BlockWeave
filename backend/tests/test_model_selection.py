"""Tests for the model-family comparison.

The comparison exists to justify a modelling decision, so the tests are
mostly about whether it can be *trusted*: does it refuse to produce numbers
from degenerate data, does it score every candidate on the same footing,
does it record a broken candidate instead of crashing, and — most
importantly — does the temporal protocol really keep the future out of the
training set.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from src.risk.features import FeatureExtractor, GraphFeatures
from src.risk.model_selection import (
    CANDIDATE_FAMILIES,
    compare_model_families,
)
from src.risk.supervised import TrainingSample
from src.risk.synthetic_data import generate_dataset

BASE = datetime(2026, 1, 1, 12, 0, 0)


def _samples(n_normal=90, n_anomalous=45, seed=5):
    """Labelled samples whose two classes coexist along the timeline.

    The synthetic generator emits every benign wallet before every
    anomalous one, which — once ``first_seen`` is assigned by position —
    would leave the classes in disjoint time windows and make a *causal*
    evaluation impossible (correctly so: no fold could be scored). These
    samples interleave the classes instead, so the temporal protocol has
    something to score.
    """
    extractor = FeatureExtractor()
    normals = []
    anomalous = []
    for wallet, kind, txs in generate_dataset(
        n_normal=n_normal, n_anomalous=n_anomalous, seed=seed
    ):
        graph = GraphFeatures(
            in_degree=3, out_degree=2, counterparty_concentration=0.4
        )
        features = extractor.extract(wallet, "ethereum", txs, graph_features=graph)
        (anomalous if kind == "anomalous" else normals).append(
            (wallet, features)
        )

    # Interleave: one anomalous wallet for every two benign ones.
    ordered: list[tuple[str, object, int]] = []
    for index in range(max(len(normals), len(anomalous))):
        if index < len(normals):
            ordered.append((normals[index][0], normals[index][1], 0))
        if index < len(anomalous):
            ordered.append((anomalous[index][0], anomalous[index][1], 1))

    samples = []
    for index, (wallet, features, label) in enumerate(ordered):
        samples.append(
            TrainingSample(
                wallet_address=wallet,
                chain="ethereum",
                label=label,
                first_seen=BASE + timedelta(days=index),
                last_seen=BASE + timedelta(days=index + 10),
                features=features,
                label_source="synthetic",
            )
        )
    return samples


# ---------------------------------------------------------------------------
# Degenerate data
# ---------------------------------------------------------------------------


def test_too_few_samples_of_a_class_refuses_to_compare():
    samples = _samples(n_normal=20, n_anomalous=1, seed=5)

    result = compare_model_families(samples, random_state=7)

    assert result["status"] == "not_enough_samples"
    assert result["candidates"] == {}
    assert result["recommendation"] is None
    assert "at least two samples of each class" in result["message"]


def test_an_empty_sample_set_is_handled():
    result = compare_model_families([], random_state=7)

    assert result["status"] == "not_enough_samples"
    assert result["n_samples"] == 0


# ---------------------------------------------------------------------------
# The comparison itself
# ---------------------------------------------------------------------------


def test_every_candidate_family_is_compared():
    result = compare_model_families(_samples(), random_state=7)

    assert result["status"] == "ok"
    for family in CANDIDATE_FAMILIES:
        assert family in result["candidates"]
        assert result["candidates"][family]["status"] == "ok"


def test_each_candidate_reports_ranking_and_calibration_metrics():
    result = compare_model_families(_samples(), random_state=7)

    for family, entry in result["candidates"].items():
        assert entry["pr_auc"] is not None, family
        assert entry["roc_auc"] is not None, family
        assert entry["precision_at_k"], family
        assert entry["recall_at_k"], family
        assert entry["lift_at_k"], family
        assert entry["brier_score"] is not None, family
        assert entry["expected_calibration_error"] is not None, family
        assert entry["n_folds_scored"] >= 1, family
        assert entry["n_samples_scored"] > 0, family
        assert 0.0 < entry["coverage"] <= 1.0, family


def test_each_candidate_reports_a_bootstrap_interval_on_pr_auc():
    result = compare_model_families(_samples(), random_state=7)

    for family, entry in result["candidates"].items():
        interval = entry["pr_auc_ci"]
        assert "ci_low" in interval and "ci_high" in interval, family
        assert interval.get("confidence") == 0.95, family


def test_the_random_split_is_reported_only_as_a_reference():
    result = compare_model_families(_samples(), random_state=7)

    for family, entry in result["candidates"].items():
        reference = entry["random_split"]
        assert reference["split_strategy"] == "stratified_random", family
        assert reference["pr_auc"] is not None, family
        assert reference["n_samples_scored"] > 0, family


def test_the_result_is_json_serialisable():
    result = compare_model_families(_samples(), random_state=7)

    encoded = json.dumps(result)

    assert json.loads(encoded)["recommendation"] == result["recommendation"]


def test_the_recommendation_names_one_of_the_compared_candidates():
    result = compare_model_families(_samples(), random_state=7)

    assert result["recommendation"] in result["candidates"]
    assert result["recommendation_reason"]


def test_the_note_explains_what_the_comparison_does_not_show():
    result = compare_model_families(_samples(), random_state=7)

    note = result["note"].lower()
    assert "does not show" in note
    assert "coverage" in note
    assert "benchmark" in note


# ---------------------------------------------------------------------------
# Robustness
# ---------------------------------------------------------------------------


def test_a_candidate_that_raises_is_recorded_as_failed():
    def _broken_factory():
        raise RuntimeError("this family is broken")

    samples = _samples()
    result = compare_model_families(
        samples,
        candidates={"broken": _broken_factory, "logistic_regression": None},
        random_state=7,
    )

    broken = result["candidates"]["broken"]
    assert broken["status"] == "failed"
    assert "this family is broken" in broken["error"]
    assert broken["pr_auc"] is None

    # The other candidate is unaffected by the failure.
    other = result["candidates"]["logistic_regression"]
    assert other["status"] == "ok"
    assert other["pr_auc"] is not None


def test_an_unknown_family_name_is_reported_rather_than_raised():
    result = compare_model_families(
        _samples(), candidates=["logistic_regression", "no_such_family"],
        random_state=7,
    )

    unknown = result["candidates"]["no_such_family"]
    assert unknown["status"] == "failed"
    assert "no_such_family" in unknown["error"]


def test_a_subset_of_families_can_be_compared():
    result = compare_model_families(
        _samples(), candidates=["logistic_regression"], random_state=7
    )

    assert list(result["candidates"]) == ["logistic_regression"]
    assert result["recommendation"] == "logistic_regression"


# ---------------------------------------------------------------------------
# Temporal causality
# ---------------------------------------------------------------------------


def test_the_temporal_protocol_never_trains_on_the_future():
    result = compare_model_families(
        _samples(), candidates=["logistic_regression"], random_state=7
    )

    folds = result["candidates"]["logistic_regression"]["temporal"]["folds"]
    scored = [fold for fold in folds if not fold.get("skipped")]

    assert scored, "the synthetic dataset should support at least one fold"
    for fold in scored:
        assert fold["train_end"] < fold["test_start"], fold
        assert fold["causal"] is True, fold


def test_the_scored_folds_are_disjoint_and_within_the_sample_set():
    result = compare_model_families(
        _samples(), candidates=["logistic_regression"], random_state=7
    )
    entry = result["candidates"]["logistic_regression"]

    folds = entry["temporal"]["folds"]
    scored = [fold for fold in folds if not fold.get("skipped")]

    assert sum(fold["n_test"] for fold in scored) == entry["n_samples_scored"]
    assert entry["n_samples_scored"] <= result["n_samples"]
    assert entry["coverage"] == round(
        entry["n_samples_scored"] / result["n_samples"], 6
    )
