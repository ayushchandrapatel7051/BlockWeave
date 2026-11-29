"""Tests for the drift-check script's extraction and reference loading."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path("/home/moon-knight/Projects/BlockWeave/BlockWeave/backend")))

import joblib
import pytest

from scripts.check_risk_drift import extract_scores, load_reference_quantiles


# ---------------------------------------------------------------------------
# extract_scores
# ---------------------------------------------------------------------------
def test_reliable_scores_are_collected():
    details = [
        {"supervised_risk_probability": 0.8, "supervised_probability_reliable": True},
        {"supervised_risk_probability": 0.2, "supervised_probability_reliable": True},
    ]
    result = extract_scores(details)
    assert result["scores"] == [0.8, 0.2]
    assert result["n_skipped_unreliable"] == 0


def test_scores_without_sufficient_history_are_excluded_by_default():
    details = [
        {"supervised_risk_probability": 0.9, "supervised_probability_reliable": False},
        {"supervised_risk_probability": 0.1, "supervised_probability_reliable": True},
    ]
    result = extract_scores(details)
    assert result["scores"] == [0.1]
    assert result["n_skipped_unreliable"] == 1


def test_unreliable_scores_can_be_included_on_request():
    details = [
        {"supervised_risk_probability": 0.9, "supervised_probability_reliable": False},
    ]
    result = extract_scores(details, include_unreliable=True)
    assert result["scores"] == [0.9]
    assert result["n_skipped_unreliable"] == 0


def test_a_score_with_no_reliability_flag_is_kept():
    # Assessments recorded before the flag existed carry a probability but
    # no verdict on it; the score is still a measurement.
    details = [{"supervised_risk_probability": 0.4}]
    result = extract_scores(details)
    assert result["scores"] == [0.4]


def test_malformed_payloads_are_skipped_not_crashed_on():
    details = [
        None,
        "not-a-dict",
        {"no_probability_here": True},
        {"supervised_risk_probability": "not-a-number"},
        {"supervised_risk_probability": 0.5},
    ]
    result = extract_scores(details)
    assert result["scores"] == [0.5]
    assert result["n_skipped_malformed"] == 4


# ---------------------------------------------------------------------------
# load_reference_quantiles
# ---------------------------------------------------------------------------
def test_a_missing_bundle_yields_no_reference(tmp_path):
    assert load_reference_quantiles(tmp_path / "nope.joblib") is None


def test_a_bundle_without_a_reference_yields_none(tmp_path):
    path = tmp_path / "model.joblib"
    joblib.dump({"version": 3, "model": object()}, path)
    assert load_reference_quantiles(path) is None


def test_a_bundle_with_a_reference_is_read(tmp_path):
    path = tmp_path / "model.joblib"
    joblib.dump({"version": 3, "score_reference": [0.1, 0.2, 0.3]}, path)
    reference = load_reference_quantiles(path)
    assert reference == pytest.approx([0.1, 0.2, 0.3])
