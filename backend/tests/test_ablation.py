"""Tests for the signal-source ablation.

The engine fuses a supervised risk model and an unsupervised anomaly
detector. Nothing in the product guarantees that both earn their vote:
a signal that carries no label information is noise presented as
evidence. These tests pin down that the ablation measures what it claims
to measure, and that it refuses to produce numbers when the data cannot
support them.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from src.risk.ablation import compare_signal_sources, signal_ablation
from src.risk.features import FeatureExtractor, GraphFeatures
from src.risk.supervised import TrainingSample
from src.risk.synthetic_data import generate_dataset

BASE = datetime(2026, 1, 1, 12, 0, 0)


def _samples(n_normal=40, n_anomalous=16, seed=5):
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


def test_the_ablation_scores_both_signals_on_a_held_out_split():
    result = signal_ablation(_samples(), test_size=0.3, random_state=7)

    assert result["status"] == "ok"
    assert "supervised" in result["signals"]
    assert "anomaly" in result["signals"]
    assert result["n_train"] + result["n_test"] == 56
    assert result["split"] == "held_out_random"


def test_each_signal_is_reported_with_ranking_metrics():
    result = signal_ablation(_samples(), random_state=7)

    for name in ("supervised", "anomaly"):
        signal = result["signals"][name]
        assert signal["n_samples"] == result["n_test"]
        assert signal["pr_auc"] is not None
        assert signal["precision_at_k"]
        assert signal["recall_at_k"]


def test_the_ablation_reports_how_redundant_the_two_signals_are():
    result = signal_ablation(_samples(), random_state=7)

    redundancy = result["redundancy"]
    assert "rank_correlation" in redundancy
    assert redundancy["rank_correlation"] is None or (
        -1.0 <= redundancy["rank_correlation"] <= 1.0
    )


def test_the_blend_is_labelled_as_a_diagnostic_not_the_production_rule():
    result = signal_ablation(_samples(), random_state=7)

    assert "blend" in result
    assert "diagnostic" in result["blend"]["note"]


def test_too_few_samples_of_a_class_refuses_to_produce_numbers():
    samples = _samples(n_normal=10, n_anomalous=1, seed=5)

    result = signal_ablation(samples, random_state=7)

    assert result["status"] == "not_enough_samples"
    assert result["signals"] == {}
    assert "at least two samples of each class" in result["message"]


def test_an_empty_sample_set_is_handled():
    result = signal_ablation([], random_state=7)

    assert result["status"] == "not_enough_samples"
    assert result["n_samples"] == 0


def test_the_comparison_alias_returns_the_same_result():
    samples = _samples(n_normal=20, n_anomalous=8, seed=2)

    assert compare_signal_sources(samples, random_state=3) == signal_ablation(
        samples, random_state=3
    )
