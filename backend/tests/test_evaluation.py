"""Tests for the behavioral risk evaluation metrics."""
import math

import pytest

from src.risk.evaluation import (
    binary_classification_report,
    calibration_table,
    expected_calibration_error,
    lift_at_k,
    precision_at_k,
    recall_at_k,
    recommend_thresholds,
    safe_div,
    select_threshold,
    threshold_for_capacity,
)


def test_safe_div_never_raises_or_returns_nan():
    assert safe_div(1, 0) == 0.0
    assert safe_div(1, 2) == 0.5
    assert safe_div(float("nan"), 2) == 0.0
    assert safe_div(1, float("nan")) == 0.0


def test_precision_recall_lift_at_k():
    y_true = [1, 0, 1, 0, 0, 0]
    y_score = [0.9, 0.8, 0.7, 0.1, 0.2, 0.3]

    # Top 2 by score are the positive at 0.9 and the negative at 0.8.
    assert precision_at_k(y_true, y_score, 2) == 0.5
    # One of the two positives is captured -> recall 0.5.
    assert recall_at_k(y_true, y_score, 2) == 0.5
    # Base rate is 2/6 = 0.333 -> lift 1.5
    assert lift_at_k(y_true, y_score, 2) == pytest.approx(1.5)
    # Top 3 adds the other positive -> precision 2/3, recall 1.0
    assert precision_at_k(y_true, y_score, 3) == pytest.approx(2 / 3)
    assert recall_at_k(y_true, y_score, 3) == 1.0


def test_k_is_clipped_to_sample_size():
    y_true = [1, 0]
    y_score = [0.9, 0.1]
    assert precision_at_k(y_true, y_score, 100) == 0.5


def test_perfect_ranking_has_pr_auc_one():
    y_true = [1, 1, 0, 0]
    y_score = [0.9, 0.8, 0.2, 0.1]
    report = binary_classification_report(y_true, y_score)
    assert report["pr_auc"] == 1.0
    assert report["roc_auc"] == 1.0
    assert report["precision_at_1pct"] == 1.0


def test_inverted_ranking_is_worse_than_random():
    y_true = [1, 1, 0, 0]
    good = binary_classification_report(y_true, [0.9, 0.8, 0.2, 0.1])
    bad = binary_classification_report(y_true, [0.1, 0.2, 0.8, 0.9])
    assert good["pr_auc"] > bad["pr_auc"]


def test_mismatched_lengths_raise():
    with pytest.raises(ValueError):
        precision_at_k([1, 0], [0.5], 1)


def test_empty_sample_raises():
    with pytest.raises(ValueError):
        precision_at_k([], [], 1)


def test_perfect_calibration_has_zero_ece():
    # 10 samples, all scored at their true probability.
    y_true = [1, 0] * 10
    y_score = [1.0, 0.0] * 10
    assert expected_calibration_error(y_true, y_score, 10) == pytest.approx(0.0)


def test_overconfident_model_has_positive_ece():
    # Half the population is positive but the model claims certainty on
    # every sample: the calibration gap is 0.5.
    y_true = [1] * 5 + [0] * 5
    y_score = [1.0] * 10
    assert expected_calibration_error(y_true, y_score, 10) == pytest.approx(0.5)


def test_calibration_table_covers_all_bins():
    rows = calibration_table([1, 0, 1, 0], [0.05, 0.15, 0.85, 0.95], n_bins=10)
    assert len(rows) == 10
    assert sum(row["count"] for row in rows) == 4
    populated = [row for row in rows if row["count"]]
    assert populated


def test_report_is_json_serializable_and_bounded():
    import json

    y_true = [1, 0, 1, 0, 0, 1, 0, 0]
    y_score = [0.9, 0.1, 0.8, 0.2, 0.3, 0.7, 0.4, 0.05]
    report = binary_classification_report(y_true, y_score)
    json.dumps(report)  # must not raise
    assert 0.0 <= report["pr_auc"] <= 1.0
    assert 0.0 <= report["roc_auc"] <= 1.0
    assert 0.0 <= report["brier_score"] <= 1.0
    assert report["n_samples"] == 8
    assert report["n_positive"] == 3


def test_report_handles_non_finite_scores():
    y_true = [1, 0]
    y_score = [float("nan"), float("inf")]
    report = binary_classification_report(y_true, y_score)
    assert math.isfinite(report["pr_auc"])
    assert math.isfinite(report["brier_score"])


def test_average_precision_is_tie_safe():
    """Tied scores must not be credited by their position in the input."""
    import numpy as np
    from src.risk.evaluation import _average_precision

    # Four samples, all with the same score: the ranking is uninformative,
    # so the average precision must be the base rate (0.5), not 1.0.
    tied = np.array([1, 1, 0, 0]), np.array([0.5, 0.5, 0.5, 0.5])
    assert _average_precision(*tied) == pytest.approx(0.5)

    # The order of tied samples must not change the result.
    y = np.array([1, 0, 1, 0])
    s = np.array([0.5, 0.5, 0.5, 0.5])
    assert _average_precision(y, s) == pytest.approx(0.5)


def test_average_precision_matches_sklearn():
    import numpy as np
    from sklearn.metrics import average_precision_score

    from src.risk.evaluation import _average_precision

    rng = np.random.default_rng(11)
    for _ in range(50):
        n = int(rng.integers(6, 40))
        y = rng.integers(0, 2, n)
        s = rng.integers(0, 5, n).astype(float)
        if y.sum() == 0:
            continue
        assert _average_precision(y, s) == pytest.approx(
            average_precision_score(y, s), abs=1e-9
        )


def test_bootstrap_interval_brackets_the_point_estimate():
    """The interval has to contain the estimate it is built around."""
    from src.risk.evaluation import bootstrap_pr_auc_ci

    y_true = [1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 1, 0]
    y_score = [0.9, 0.1, 0.8, 0.2, 0.7, 0.3, 0.6, 0.4, 0.2, 0.1, 0.95, 0.05]

    result = bootstrap_pr_auc_ci(y_true, y_score, n_bootstrap=200)

    assert result["ci_low"] <= result["pr_auc"] <= result["ci_high"]
    assert result["confidence"] == 0.95
    assert result["n_bootstrap"] > 0


def test_bootstrap_interval_is_reproducible():
    from src.risk.evaluation import bootstrap_pr_auc_ci

    y_true = [1, 0] * 10
    y_score = [0.9, 0.1] * 10

    first = bootstrap_pr_auc_ci(y_true, y_score, n_bootstrap=50, random_state=7)
    second = bootstrap_pr_auc_ci(y_true, y_score, n_bootstrap=50, random_state=7)

    assert first == second


def test_bootstrap_interval_refuses_a_sample_that_is_too_small():
    from src.risk.evaluation import bootstrap_pr_auc_ci

    result = bootstrap_pr_auc_ci([1, 0], [0.9, 0.1], n_bootstrap=10)

    assert result["ci_low"] is None
    assert result["ci_high"] is None
    assert result["n_bootstrap"] == 0


# ---------------------------------------------------------------------------
# Operating thresholds
# ---------------------------------------------------------------------------


def test_threshold_for_capacity_selects_the_top_k_wallets():
    y_true = [1, 0, 1, 0, 0]
    y_score = [0.9, 0.8, 0.7, 0.6, 0.5]

    result = threshold_for_capacity(y_true, y_score, 2)

    assert result["capacity"] == 2
    # The score of the last wallet in the top-2 set.
    assert result["threshold"] == 0.8
    assert result["n_flagged"] == 2
    # One of the two flagged wallets is a confirmed risk wallet.
    assert result["expected_precision"] == 0.5
    # One of the two positives is in the flagged set.
    assert result["expected_recall"] == 0.5
    assert result["base_rate"] == 0.4


def test_threshold_for_capacity_keeps_tied_wallets_together():
    y_true = [1, 0, 1, 0]
    y_score = [0.9, 0.9, 0.5, 0.5]

    result = threshold_for_capacity(y_true, y_score, 1)

    # The threshold is the tied score, so both tied wallets are flagged:
    # the score cannot separate them, so neither may be dropped.
    assert result["threshold"] == 0.9
    assert result["n_flagged"] == 2
    assert result["expected_precision"] == 0.5
    assert result["expected_recall"] == 0.5


def test_threshold_for_capacity_clips_a_capacity_above_the_sample_size():
    y_true = [1, 0, 1]
    y_score = [0.9, 0.5, 0.7]

    result = threshold_for_capacity(y_true, y_score, 100)

    assert result["capacity"] == 3
    assert result["threshold"] == 0.5
    assert result["n_flagged"] == 3
    assert result["expected_recall"] == 1.0


def test_threshold_for_capacity_reports_an_empty_sample_instead_of_raising():
    result = threshold_for_capacity([], [], 10)

    assert result["threshold"] is None
    assert result["expected_precision"] is None
    assert result["expected_recall"] is None
    assert result["note"]


def test_threshold_for_capacity_reports_a_sample_without_positives():
    result = threshold_for_capacity([0, 0, 0], [0.9, 0.5, 0.1], 2)

    assert result["threshold"] is None
    assert result["expected_precision"] is None
    assert result["expected_recall"] is None
    assert result["note"]


def test_select_threshold_reaches_the_requested_recall():
    y_true = [1, 1, 0, 0]
    y_score = [0.9, 0.8, 0.7, 0.6]

    result = select_threshold(y_true, y_score, target_recall=1.0)

    assert result["status"] == "ok"
    # The tightest cut-off that still catches both positives.
    assert result["threshold"] == 0.8
    assert result["n_flagged"] == 2
    assert result["recall"] == 1.0
    assert result["precision"] == 1.0


def test_select_threshold_reports_an_unachievable_target():
    # The highest-scoring wallet is benign, so no cut-off can be more than
    # half precise on this sample.
    y_true = [0, 1, 0, 1]
    y_score = [0.9, 0.8, 0.7, 0.6]

    result = select_threshold(y_true, y_score, target_precision=0.9)

    assert result["status"] == "unachievable"
    assert result["best_achievable"]["max_precision"] == 0.5
    assert result["note"]


def test_select_threshold_needs_a_target():
    with pytest.raises(ValueError):
        select_threshold([1, 0], [0.9, 0.1])


def test_recommend_thresholds_returns_one_entry_per_capacity():
    y_true = [1, 0, 1, 0, 0]
    y_score = [0.9, 0.8, 0.7, 0.6, 0.5]

    result = recommend_thresholds(y_true, y_score, capacities=(1, 2, 3))

    assert result["n_samples"] == 5
    assert result["n_positive"] == 2
    assert result["base_rate"] == 0.4
    assert len(result["thresholds"]) == 3
    for entry in result["thresholds"]:
        for key in (
            "capacity",
            "threshold",
            "n_flagged",
            "expected_precision",
            "expected_recall",
            "base_rate",
        ):
            assert key in entry
    assert [entry["capacity"] for entry in result["thresholds"]] == [1, 2, 3]


def test_recommend_thresholds_survives_an_empty_sample():
    result = recommend_thresholds([], [], capacities=(10,))

    assert result["n_samples"] == 0
    assert result["n_positive"] == 0
    assert len(result["thresholds"]) == 1
    assert result["thresholds"][0]["threshold"] is None
