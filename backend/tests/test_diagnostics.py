"""Tests for the label-confound diagnostics.

The dataset has no analyst ground truth, so the label is a construct. When
the two classes differ systematically in a measured feature, the model
learns that feature instead of the risk signal, and every metric is
inflated by the artifact. These tests pin down that the diagnostics detect
the difference and describe it.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from src.risk.diagnostics import (
    class_overlap_report,
    class_profile_report,
    common_support,
    confound_verdict,
    ks_statistic,
)
from src.risk.features import WalletFeatures
from src.risk.supervised import TrainingSample

BASE = datetime(2024, 1, 1)


def _sample(name: str, label: int, **features):
    return TrainingSample(
        wallet_address=name,
        chain="ethereum",
        label=label,
        first_seen=BASE,
        features=WalletFeatures(wallet_address=name, chain="ethereum", **features),
        label_source="test",
    )


def test_identical_distributions_have_no_separation():
    assert ks_statistic([1, 2, 3, 4], [1, 2, 3, 4]) == 0.0


def test_disjoint_distributions_are_fully_separated():
    assert ks_statistic([1, 2, 3], [10, 11, 12]) == 1.0


def test_an_empty_sample_is_not_a_separation():
    assert ks_statistic([], [1, 2, 3]) == 0.0


def test_a_feature_that_splits_the_classes_is_flagged_as_a_confound():
    samples = []
    for index in range(10):
        samples.append(_sample(f"p{index}", 1, wallet_age_days=400.0 + index))
        samples.append(_sample(f"n{index}", 0, wallet_age_days=0.1 * index))

    report = class_profile_report(samples, ["wallet_age_days"])

    assert report["confounded_features"] == ["wallet_age_days"]
    row = report["features"][0]
    assert row["ks"] > 0.9
    assert row["separation"] == "extreme"
    assert row["confounded"] is True


def test_a_feature_that_overlaps_is_not_flagged():
    samples = []
    for index in range(10):
        samples.append(_sample(f"p{index}", 1, transaction_count=20 + index % 3))
        samples.append(_sample(f"n{index}", 0, transaction_count=20 + index % 3))

    report = class_profile_report(samples, ["transaction_count"])

    assert report["confounded_features"] == []
    assert report["features"][0]["ks"] == 0.0


def test_the_report_states_the_class_sizes():
    samples = [_sample("p0", 1), _sample("n0", 0), _sample("n1", 0)]

    report = class_profile_report(samples, ["transaction_count"])

    assert report["n_positive"] == 1
    assert report["n_negative"] == 2


def test_the_verdict_names_the_confounded_features():
    verdict = confound_verdict(["wallet_age_days"], 38, 120)

    assert "wallet_age_days" in verdict
    assert "sampling" in verdict.lower()


def test_a_clean_verdict_says_so():
    verdict = confound_verdict([], 38, 120)

    assert "No feature" in verdict


def test_common_support_is_full_for_identical_distributions():
    support = common_support([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])

    # The raw containment is capped by the width of the band (the middle
    # half), so it is normalised before being reported.
    assert support["a_in_b"] == pytest.approx(0.6)
    assert support["overlap"] == 1.0


def test_common_support_is_zero_for_disjoint_distributions():
    support = common_support([1, 2, 3], [100, 200, 300])

    assert support["overlap"] == 0.0
    assert support["a_in_b"] == 0.0
    assert support["b_in_a"] == 0.0


def test_common_support_ignores_an_empty_sample():
    support = common_support([], [1, 2, 3])

    assert support["overlap"] == 0.0
    assert support["a_range"] is None


def test_common_support_is_not_inflated_by_a_single_outlier():
    # One extreme value must not widen the reference range enough to
    # swallow the other class.
    support = common_support([1, 2, 3, 4, 1000], [1, 2, 3, 4, 5])

    assert support["b_in_a"] == pytest.approx(0.6)
    assert support["overlap"] == 1.0


def test_the_profile_report_carries_the_overlap_of_each_feature():
    samples = []
    for index in range(10):
        samples.append(_sample(f"p{index}", 1, wallet_age_days=400.0 + index))
        samples.append(_sample(f"n{index}", 0, wallet_age_days=0.1 * index))

    report = class_profile_report(samples, feature_names=["wallet_age_days"])

    row = report["features"][0]
    assert row["overlap"]["overlap"] == 0.0
    assert "wallet_age_days" in report["low_overlap_features"]


def test_a_shared_feature_keeps_a_high_common_support():
    samples = []
    for index in range(10):
        samples.append(_sample(f"p{index}", 1, transaction_count=10.0 + (index % 3)))
        samples.append(_sample(f"n{index}", 0, transaction_count=10.0 + (index % 3)))

    report = class_profile_report(samples, feature_names=["transaction_count"])

    assert report["features"][0]["overlap"]["overlap"] == 1.0
    assert report["low_overlap_features"] == []


def test_the_overlap_report_ranks_the_least_overlapping_feature_first():
    samples = []
    for index in range(10):
        samples.append(_sample(f"p{index}", 1, wallet_age_days=400.0 + index))
        samples.append(_sample(f"n{index}", 0, wallet_age_days=0.1 * index))
    for index in range(10):
        samples.append(
            _sample(
                f"q{index}",
                1,
                wallet_age_days=400.0 + index,
                transaction_count=10.0 + (index % 3),
            )
        )
        samples.append(
            _sample(
                f"m{index}",
                0,
                wallet_age_days=0.1 * index,
                transaction_count=10.0 + (index % 3),
            )
        )

    report = class_overlap_report(samples, feature_names=["wallet_age_days", "transaction_count"])

    assert report["features"][0]["feature"] == "wallet_age_days"
    assert report["features"][0]["overlap"]["overlap"] == 0.0
    assert report["features"][1]["overlap"]["overlap"] == 1.0


def test_the_verdict_names_low_overlap_features_when_there_is_no_confound():
    verdict = confound_verdict([], 10, 10, ["wallet_age_days"])

    assert "wallet_age_days" in verdict
    assert "No feature separates" in verdict
