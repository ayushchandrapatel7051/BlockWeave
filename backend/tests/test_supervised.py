"""Tests for the supervised behavioral risk model."""
import math
from datetime import datetime, timedelta

import pytest

from src.risk.features import (
    MODEL_FEATURES,
    PROXIMITY_GRAPH_FEATURES,
    STRUCTURAL_GRAPH_FEATURES,
    FeatureExtractor,
    GraphFeatures,
    WalletFeatures,
)
from src.risk.supervised import (
    LABEL_LEAKAGE_FEATURES,
    SUPERVISED_FEATURES,
    SupervisedRiskModel,
    TrainingSample,
    random_split_evaluate,
    walk_forward_evaluate,
)
from src.risk.synthetic_data import generate_dataset

BASE = datetime(2026, 1, 1, 12, 0, 0)


def _samples(n_normal=30, n_anomalous=12, seed=3):
    """Build labelled samples from the synthetic generator."""
    extractor = FeatureExtractor()
    samples = []
    for index, (wallet, kind, txs) in enumerate(
        generate_dataset(n_normal=n_normal, n_anomalous=n_anomalous, seed=seed)
    ):
        graph = GraphFeatures(in_degree=3, out_degree=2, counterparty_concentration=0.4)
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
# Feature schema / leakage control
# ---------------------------------------------------------------------------


def test_supervised_features_exclude_proximity_features():
    """Proximity-to-sanctions features would leak a sanctions-derived label."""
    for name in PROXIMITY_GRAPH_FEATURES:
        assert name not in SUPERVISED_FEATURES


def test_supervised_features_include_structural_graph_features():
    for name in STRUCTURAL_GRAPH_FEATURES:
        assert name in SUPERVISED_FEATURES
    assert "graph_available" in SUPERVISED_FEATURES


def test_supervised_features_exclude_label_leaking_features():
    """Wallet age separates the classes by construction, not by behaviour."""
    for name in LABEL_LEAKAGE_FEATURES:
        assert name not in SUPERVISED_FEATURES
    assert "wallet_age_days" in LABEL_LEAKAGE_FEATURES


def test_the_unsupervised_model_still_uses_wallet_age():
    """With no labels there is nothing for age to leak."""
    assert "wallet_age_days" in MODEL_FEATURES


def test_build_vector_uses_nan_for_missing_graph_features():
    features = WalletFeatures(wallet_address="0x1", chain="ethereum")
    vector = SupervisedRiskModel.build_vector(features)
    assert len(vector) == len(SUPERVISED_FEATURES)
    graph_start = len(SUPERVISED_FEATURES) - 1 - len(STRUCTURAL_GRAPH_FEATURES)
    assert all(math.isnan(v) for v in vector[graph_start:-1])
    assert vector[-1] == 0.0  # graph_available


def test_build_vector_marks_available_graph_features():
    features = WalletFeatures(
        wallet_address="0x1",
        chain="ethereum",
        graph=GraphFeatures(in_degree=4, out_degree=1),
    )
    vector = SupervisedRiskModel.build_vector(features)
    assert vector[-1] == 1.0
    assert not math.isnan(vector[0])


# ---------------------------------------------------------------------------
# Training / prediction
# ---------------------------------------------------------------------------


def test_train_then_predict(tmp_path):
    samples = _samples()
    model = SupervisedRiskModel(model_path=str(tmp_path / "model.joblib"))
    meta = model.train(samples, save=True)

    assert model.is_ready is True
    assert meta["n_training_samples"] == len(samples)
    assert meta["n_positive"] == sum(s.label for s in samples)
    assert "pr_auc" in meta["validation_report"]

    prediction = model.predict(samples[0].features)
    assert prediction.model_available is True
    assert 0.0 <= prediction.risk_probability <= 1.0
    assert prediction.risk_score == pytest.approx(prediction.risk_probability * 100)


def test_predict_without_a_model_is_honest():
    model = SupervisedRiskModel(model_path="/nonexistent/model.joblib")
    prediction = model.predict(WalletFeatures(wallet_address="0x1", chain="ethereum"))
    assert prediction.model_available is False
    assert prediction.risk_probability == 0.0


def test_train_requires_two_classes(tmp_path):
    model = SupervisedRiskModel(model_path=str(tmp_path / "m.joblib"))
    samples = _samples()
    with pytest.raises(ValueError):
        model.train([s for s in samples if s.label == 1], save=False)


def test_model_persistence_roundtrip(tmp_path):
    samples = _samples()
    path = str(tmp_path / "model.joblib")
    model = SupervisedRiskModel(model_path=path)
    model.train(samples, save=True)

    reloaded = SupervisedRiskModel(model_path=path)
    assert reloaded.load() is True
    assert reloaded.is_ready is True

    original = model.predict(samples[0].features).risk_probability
    restored = reloaded.predict(samples[0].features).risk_probability
    assert original == pytest.approx(restored, abs=1e-9)


def test_load_refuses_a_stale_feature_schema(tmp_path):
    import joblib

    samples = _samples()
    path = str(tmp_path / "model.joblib")
    model = SupervisedRiskModel(model_path=path)
    model.train(samples, save=True)

    bundle = joblib.load(path)
    bundle["feature_names"] = list(bundle["feature_names"]) + ["extra_feature"]
    joblib.dump(bundle, path)

    reloaded = SupervisedRiskModel(model_path=path)
    assert reloaded.load() is False
    assert reloaded.is_ready is False


# ---------------------------------------------------------------------------
# Explainability
# ---------------------------------------------------------------------------


def test_explain_returns_ranked_contributions(tmp_path):
    samples = _samples()
    model = SupervisedRiskModel(model_path=str(tmp_path / "m.joblib"))
    model.train(samples, save=False)

    contributions = model.predict(samples[0].features).contributions
    assert contributions
    assert all(
        {"feature", "value", "contribution", "direction"} <= set(c)
        for c in contributions
    )
    magnitudes = [abs(c["contribution"]) for c in contributions]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_permutation_importance_is_reported(tmp_path):
    samples = _samples()
    model = SupervisedRiskModel(model_path=str(tmp_path / "m.joblib"))
    model.train(samples, save=False)

    X = model.build_matrix([s.features for s in samples])
    y = [s.label for s in samples]
    importance = model.permutation_importance(X, y, n_repeats=2)
    assert importance
    assert {row["feature"] for row in importance} == set(SUPERVISED_FEATURES)
    assert importance == sorted(importance, key=lambda r: r["importance"], reverse=True)


# ---------------------------------------------------------------------------
# Evaluation harnesses
# ---------------------------------------------------------------------------


def test_walk_forward_evaluate_produces_folds():
    samples = _samples()
    report = walk_forward_evaluate(samples, n_splits=3)
    assert report["split_strategy"] == "temporal_cohort_walk_forward"
    assert report["n_samples"] == len(samples)
    assert "out_of_fold" in report


def test_random_split_baseline_produces_folds():
    samples = _samples()
    report = random_split_evaluate(samples, n_splits=3)
    assert report["split_strategy"] == "stratified_random"
    assert report["out_of_fold"].get("pr_auc") is not None


def test_walk_forward_needs_enough_samples():
    report = walk_forward_evaluate(_samples(n_normal=2, n_anomalous=1), n_splits=3)
    assert report.get("error") == "not_enough_samples"


def _interleaved_samples(days: int = 20):
    """Both classes observed at every timestamp."""
    samples = []
    for index in range(days):
        for label in (0, 1):
            samples.append(
                TrainingSample(
                    wallet_address=f"{label}-{index}",
                    chain="ethereum",
                    label=label,
                    first_seen=BASE + timedelta(days=index),
                    features=WalletFeatures(
                        wallet_address=f"{label}-{index}", chain="ethereum"
                    ),
                    label_source="test",
                )
            )
    return samples


def test_causal_temporal_evaluate_keeps_both_classes_in_every_fold():
    """Every scored window must contain positives and negatives."""
    from src.risk.supervised import causal_temporal_evaluate

    report = causal_temporal_evaluate(_interleaved_samples(), n_splits=3)

    scored = [f for f in report["folds"] if not f.get("skipped")]
    assert scored, report
    for fold in scored:
        assert fold["n_test_positive"] > 0
        assert fold["n_test"] > fold["n_test_positive"]  # negatives present too

    oof = report["out_of_fold"]
    assert oof["n_positive"] > 0
    assert oof["n_samples"] == sum(f["n_test"] for f in scored)


def test_causal_temporal_never_trains_on_a_newer_wallet():
    """The training set of a fold is strictly older than its test set."""
    from src.risk.supervised import causal_temporal_evaluate

    report = causal_temporal_evaluate(_interleaved_samples(), n_splits=3)

    for fold in report["folds"]:
        if fold.get("skipped"):
            continue
        assert fold["train_end"] < fold["test_start"]
        assert fold["causal"] is True


def test_causal_temporal_reports_coverage():
    from src.risk.supervised import causal_temporal_evaluate

    report = causal_temporal_evaluate(_interleaved_samples(), n_splits=3)

    assert 0 < report["coverage"] <= 1
    assert report["n_samples_scored_out_of_fold"] == sum(
        f["n_test"] for f in report["folds"] if not f.get("skipped")
    )


def test_causal_temporal_refuses_to_score_when_the_classes_never_overlap():
    """Positives from 2019 and negatives from 2026 cannot be split causally.

    Any window containing both classes would have to be trained on
    negatives that are newer than the positives it scores, which is exactly
    the leakage the causal rule exists to prevent. The evaluator must say
    so rather than produce a number.
    """
    from src.risk.supervised import causal_temporal_evaluate

    samples = []
    for index in range(20):
        samples.append(
            TrainingSample(
                wallet_address=f"pos-{index}",
                chain="ethereum",
                label=1,
                first_seen=BASE + timedelta(days=index),
                features=WalletFeatures(
                    wallet_address=f"pos-{index}", chain="ethereum"
                ),
                label_source="test",
            )
        )
        samples.append(
            TrainingSample(
                wallet_address=f"neg-{index}",
                chain="ethereum",
                label=0,
                first_seen=BASE + timedelta(days=365 + index),
                features=WalletFeatures(
                    wallet_address=f"neg-{index}", chain="ethereum"
                ),
                label_source="test",
            )
        )

    report = causal_temporal_evaluate(samples, n_splits=3)

    assert report["status"] == "no_causal_folds"
    assert not [f for f in report["folds"] if not f.get("skipped")]
    assert report["coverage"] == 0
    assert "sampling" in report["message"].lower()
