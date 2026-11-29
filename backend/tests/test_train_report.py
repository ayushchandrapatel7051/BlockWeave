"""Tests for the training report renderer.

The report is the artefact an analyst reads before trusting the model, so
the things it must *not* do matter as much as the numbers it prints: it
must not present a leaked split as a temporal result, and it must not
hide the fact that the two classes are separable on nothing but age.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path("/home/moon-knight/Projects/BlockWeave/BlockWeave/backend")))

from scripts.train_risk_model import render_report


def _report(walk_forward, confound=None, review_capacity=None):
    return {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "dataset": {"n_samples": 100, "label_breakdown": {}},
        "confound_audit": confound or {},
        "walk_forward": walk_forward,
        "review_capacity": review_capacity or {},
        "random_split_baseline": {},
        "permutation_importance": [],
        "artifacts": {},
    }


def test_a_failed_causal_evaluation_is_stated_not_scored():
    report = _report(
        {
            "status": "no_causal_folds",
            "message": "The classes do not coexist in time.",
            "coverage": 0,
            "n_samples": 100,
            "class_time_ranges": {
                "positive": {"min": "2019-01-01", "max": "2024-01-01"},
                "negative": {"min": "2025-01-01", "max": "2026-01-01"},
            },
            "folds": [],
        }
    )

    markdown = render_report(report)

    assert "no_causal_folds" in markdown
    assert "2019-01-01" in markdown
    # No metric may be quoted for an evaluation that did not run.
    assert "Out-of-fold over" not in markdown


def test_a_scored_evaluation_reports_its_coverage():
    report = _report(
        {
            "status": "ok",
            "coverage": 0.25,
            "n_samples": 100,
            "n_samples_scored_out_of_fold": 25,
            "n_splits": 4,
            "n_folds_scored": 2,
            "out_of_fold": {
                "n_samples": 25,
                "n_positive": 8,
                "pr_auc": 0.61,
                "roc_auc": 0.72,
                "precision_at_1pct": 1.0,
                "recall_at_1pct": 0.25,
                "brier_score": 0.1,
                "expected_calibration_error": 0.05,
                "precision_at_k": {"10": 0.8},
                "recall_at_k": {"10": 0.4},
                "lift_at_k": {"10": 3.2},
            },
            "folds": [
                {
                    "fold": 0,
                    "n_train": 40,
                    "n_test": 25,
                    "n_test_positive": 8,
                    "pr_auc": 0.61,
                    "precision_at_1pct": 1.0,
                    "train_end": "2024-01-01T00:00:00",
                    "test_start": "2025-01-01T00:00:00",
                }
            ],
        }
    )

    markdown = render_report(report)

    assert "PR-AUC | 0.61" in markdown
    assert "Coverage" in markdown
    assert "train ends 2024-01-01" in markdown


def test_the_confound_audit_is_rendered():
    report = _report(
        {"status": "no_causal_folds", "message": "x", "folds": []},
        confound={
            "features": [
                {
                    "feature": "wallet_age_days",
                    "ks": 0.77,
                    "separation": "high",
                    "positive": {"median": 468.0},
                    "negative": {"median": 0.08},
                }
            ],
            "verdict": "wallet_age_days separates the classes.",
            "confounded_features": ["wallet_age_days"],
        },
    )

    markdown = render_report(report)

    assert "Label confound audit" in markdown
    assert "wallet_age_days" in markdown
    assert "0.77" in markdown


def test_the_matched_control_caveat_is_always_present():
    markdown = render_report(_report({"status": "no_causal_folds", "message": "x", "folds": []}))

    assert "matched control" in markdown.lower()


def _review_capacity():
    return {
        "derived_from": "causal_temporal_evaluate — out-of-fold predictions",
        "n_out_of_fold_samples": 100,
        "base_rate": 0.1,
        "n_samples": 100,
        "n_positive": 10,
        "thresholds": [
            {
                "capacity": 10,
                "threshold": 0.8123,
                "n_flagged": 10,
                "expected_precision": 0.8,
                "expected_recall": 0.8,
                "base_rate": 0.1,
            },
            {
                "capacity": 25,
                "threshold": 0.4512,
                "n_flagged": 27,
                "expected_precision": 0.6,
                "expected_recall": 0.9,
                "base_rate": 0.1,
            },
        ],
    }


def test_the_review_capacity_section_reports_the_derived_thresholds():
    report = _report(
        {"status": "no_causal_folds", "message": "x", "folds": []},
        review_capacity=_review_capacity(),
    )

    markdown = render_report(report)

    assert "## Review capacity" in markdown
    assert "| Capacity | Flagged | Threshold | Expected precision | Expected recall |" in markdown
    assert "10" in markdown and "25" in markdown
    assert "0.8123" in markdown
    assert "0.4512" in markdown


def test_a_missing_review_capacity_says_so_instead_of_guessing():
    report = _report({"status": "no_causal_folds", "message": "x", "folds": []})

    markdown = render_report(report)

    assert "## Review capacity" in markdown
    assert "could not be derived" in markdown
    # A default threshold must never be presented as a recommendation.
    assert "0.5" not in markdown.split("## Review capacity", 1)[1].split("##", 1)[0]


def test_a_degenerate_review_capacity_says_so_instead_of_guessing():
    report = _report(
        {"status": "no_causal_folds", "message": "x", "folds": []},
        review_capacity={
            "derived_from": "causal_temporal_evaluate — out-of-fold predictions",
            "n_out_of_fold_samples": 0,
            "base_rate": None,
            "n_samples": 0,
            "n_positive": 0,
            "thresholds": [
                {
                    "capacity": 10,
                    "threshold": None,
                    "n_flagged": 0,
                    "expected_precision": None,
                    "expected_recall": None,
                    "base_rate": None,
                    "note": "No positive samples.",
                }
            ],
        },
    )

    markdown = render_report(report)

    assert "## Review capacity" in markdown
    assert "could not be derived" in markdown


def test_the_signal_ablation_is_rendered():
    report = _report({"status": "no_causal_folds", "message": "x", "folds": []})
    report["signal_ablation"] = {
        "status": "ok",
        "signals": {
            "supervised": {
                "pr_auc": 0.61,
                "roc_auc": 0.72,
                "precision_at_k": {"10": 0.8},
                "recall_at_k": {"10": 0.4},
            },
            "anomaly": {
                "pr_auc": 0.42,
                "roc_auc": 0.55,
                "precision_at_k": {"10": 0.5},
                "recall_at_k": {"10": 0.2},
            },
        },
        "redundancy": {"rank_correlation": 0.83},
        "blend": {"pr_auc": 0.66},
    }

    markdown = render_report(report)

    assert "Signal ablation" in markdown
    assert "0.83" in markdown
    assert "0.66" in markdown


def test_a_failed_ablation_is_stated_not_scored():
    report = _report({"status": "no_causal_folds", "message": "x", "folds": []})
    report["signal_ablation"] = {
        "status": "not_enough_samples",
        "message": "at least two samples of each class",
        "signals": {},
    }

    markdown = render_report(report)

    assert "not_enough_samples" in markdown
    assert "at least two samples of each class" in markdown


def test_the_model_family_comparison_is_rendered():
    report = _report({"status": "no_causal_folds", "message": "x", "folds": []})
    report["model_comparison"] = {
        "status": "ok",
        "candidates": {
            "logistic_regression": {
                "pr_auc": 0.58,
                "roc_auc": 0.74,
                "pr_auc_ci": {"ci_low": 0.44, "ci_high": 0.71},
                "n_folds_scored": 2,
                "coverage": 0.67,
                "n_samples_scored": 206,
                "random_split": {"pr_auc": 0.66},
            },
            "hist_gradient_boosting": {
                "pr_auc": 0.63,
                "roc_auc": 0.81,
                "pr_auc_ci": {"ci_low": 0.50, "ci_high": 0.77},
                "n_folds_scored": 2,
                "coverage": 0.67,
                "n_samples_scored": 206,
                "random_split": {"pr_auc": 0.71},
            },
        },
        "recommendation": "hist_gradient_boosting",
        "recommendation_reason": "'hist_gradient_boosting' has the highest causal out-of-fold PR-AUC",
    }

    markdown = render_report(report)

    assert "Model family comparison" in markdown
    assert "logistic_regression" in markdown
    assert "0.63" in markdown
    assert "0.500–0.770" in markdown
    assert "hist_gradient_boosting" in markdown


def test_a_model_comparison_that_could_not_run_says_so():
    report = _report({"status": "no_causal_folds", "message": "x", "folds": []})
    report["model_comparison"] = {
        "status": "not_enough_samples",
        "message": "needs two samples of each class",
    }

    markdown = render_report(report)

    assert "not_enough_samples" in markdown
    assert "needs two samples of each class" in markdown
