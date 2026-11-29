"""Tests for the risk-assessment persistence and the API response helper.

The risk engine produces far more than the three compact columns
(``risk_score`` / ``risk_level`` / ``risk_factors``). The full assessment
is stored in ``Analysis.risk_assessment`` as JSON, and the GET route merges
the extra context back in — while keeping the compact columns
authoritative so analyses stored before the JSON column existed still
render correctly.
"""
from __future__ import annotations

from types import SimpleNamespace

from src.api.routes.analysis import _risk_assessment_block


def _analysis(**kwargs):
    base = {
        "risk_score": 72,
        "risk_level": "high",
        "risk_factors": ["velocity", "counterparty concentration"],
        "risk_assessment": None,
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_no_risk_score_means_no_block():
    assert _risk_assessment_block(_analysis(risk_score=None)) is None


def test_compact_columns_alone_produce_the_legacy_shape():
    block = _risk_assessment_block(_analysis())

    assert block["risk_score"] == 72
    assert block["risk_level"] == "high"
    assert block["risk_factors"] == ["velocity", "counterparty concentration"]
    assert block["factor_count"] == 2
    # No behavioural context was stored, so none is invented.
    assert "supervised_risk_probability" not in block
    assert "score_breakdown" not in block


def test_stored_assessment_is_merged_in():
    block = _risk_assessment_block(
        _analysis(
            risk_assessment={
                "description": "High risk: layered behavioural signal",
                "supervised_risk_probability": 0.81,
                "supervised_model_available": True,
                "behavioral_attributions": [
                    {"feature": "tx_velocity", "impact": 0.22}
                ],
                "evidence_quality": "good",
                "data_completeness": 0.9,
                "graph_features": {"in_degree": 12},
                "score_breakdown": {"behavioral_signal": 1.0},
            }
        )
    )

    assert block["supervised_risk_probability"] == 0.81
    assert block["supervised_model_available"] is True
    assert block["behavioral_attributions"][0]["feature"] == "tx_velocity"
    assert block["evidence_quality"] == "good"
    assert block["data_completeness"] == 0.9
    assert block["graph_features"] == {"in_degree": 12}
    assert block["score_breakdown"] == {"behavioral_signal": 1.0}


def test_the_compact_columns_stay_authoritative_over_the_json_detail():
    """A stale description in the JSON must not override the summary."""
    block = _risk_assessment_block(
        _analysis(
            risk_score=10,
            risk_level="low",
            risk_assessment={"description": "Critical risk", "risk_level": "critical"},
        )
    )

    assert block["risk_score"] == 10
    assert block["risk_level"] == "low"
    assert block["description"] == "Critical risk"  # the richer description wins


def test_a_malformed_stored_assessment_is_ignored():
    block = _risk_assessment_block(_analysis(risk_assessment=["not", "a", "dict"]))

    assert block["risk_score"] == 72
    assert "score_breakdown" not in block
