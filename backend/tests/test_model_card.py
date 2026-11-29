"""Tests for the model card and the score-provenance fields it ships with.

The model card is the analyst-facing answer to "how old is this model, what
was it trained on, and what does it not know?". It travels with every score,
so these tests check both the card itself and that the serving path actually
attaches it.
"""
from __future__ import annotations

import pytest

from src.risk.model_card import (
    LABEL_DEFINITION,
    build_model_card,
    model_card_summary,
)
from src.risk.scoring import RiskScorer

METADATA = {
    "model_path": "models/risk_supervised_model.joblib",
    "trained_at": "2026-01-01T00:00:00+00:00",
    "n_training_samples": 309,
    "class_counts": {"positive": 109, "negative": 200},
    "calibrated": True,
    "feature_names": ["tx_velocity_per_hour", "burst_frequency"],
    "n_features": 2,
    "has_score_reference": True,
}


# ---------------------------------------------------------------------------
# build_model_card
# ---------------------------------------------------------------------------
def test_a_card_without_metadata_says_the_model_is_not_loaded():
    card = build_model_card(None)
    assert card["available"] is False
    assert card["n_training_samples"] == 0
    assert card["trained_at"] is None
    assert any("No trained model" in item for item in card["limitations"])


def test_the_card_reports_the_training_population():
    card = build_model_card(METADATA)
    assert card["available"] is True
    assert card["trained_at"] == METADATA["trained_at"]
    assert card["n_training_samples"] == 309
    assert card["class_counts"] == {"positive": 109, "negative": 200}
    assert card["n_features"] == 2
    assert card["label_definition"] == LABEL_DEFINITION
    assert card["model_path"] == METADATA["model_path"]
    assert card["drift_monitorable"] is True


def test_an_uncalibrated_model_is_flagged_in_the_limitations():
    metadata = dict(METADATA, calibrated=False)
    card = build_model_card(metadata)
    assert card["calibrated"] is False
    assert any(
        "not calibrated" in item for item in card["limitations"]
    )


def test_the_weak_label_limitation_is_always_present():
    card = build_model_card(METADATA)
    assert any("weak" in item.lower() for item in card["limitations"])


def test_extra_limitations_are_appended():
    card = build_model_card(METADATA, limitations=["Sanctions list is US-only."])
    assert card["limitations"][-1] == "Sanctions list is US-only."


def test_the_card_is_json_serialisable():
    import json

    json.dumps(build_model_card(METADATA))


# ---------------------------------------------------------------------------
# model_card_summary
# ---------------------------------------------------------------------------
def test_the_summary_states_that_no_model_is_loaded():
    assert "No trained model" in model_card_summary(build_model_card(None))


def test_the_summary_mentions_the_training_size():
    summary = model_card_summary(build_model_card(METADATA))
    assert "309" in summary
    assert "calibrated" in summary


# ---------------------------------------------------------------------------
# Serving path
# ---------------------------------------------------------------------------
def test_a_served_score_carries_a_model_card(db_session, make_tx, base_time):
    from datetime import timedelta

    txs = [
        make_tx("0xCP%d" % (i % 4), "0xCARD", 1.0 + 0.1 * i,
                 base_time + timedelta(hours=6 * i))
        for i in range(12)
    ]
    scorer = RiskScorer(db_session)
    result = scorer.calculate_risk_score("0xCARD", "ethereum", txs)

    card = result.get("model_card")
    assert isinstance(card, dict)
    assert "available" in card
    assert isinstance(card.get("limitations"), list)
    assert card["limitations"], "a model card must always state its limits"


def test_the_score_reports_whether_the_probability_can_be_trusted(
    db_session, make_tx, base_time
):
    from datetime import timedelta

    txs = [
        make_tx("0xCP%d" % (i % 4), "0xCARD2", 1.0 + 0.1 * i,
                 base_time + timedelta(hours=6 * i))
        for i in range(12)
    ]
    scorer = RiskScorer(db_session)
    result = scorer.calculate_risk_score("0xCARD2", "ethereum", txs)

    assert "supervised_probability_reliable" in result
    assert isinstance(result["supervised_probability_reliable"], bool)
    assert (
        "supervised_probability_reliable"
        in result["score_breakdown"]
    )
