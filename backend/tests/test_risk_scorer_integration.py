"""Integration tests for RiskScorer <-> ML/intelligence adaptive fusion.

Focus areas:
  * backward-compatible response contract (legacy fields preserved)
  * deterministic intelligence (sanctions) remains authoritative
  * behavioral anomaly is a bounded, adaptive, investigative-only signal
  * graceful degradation when the model is disabled/missing/incompatible
  * robustness to empty / NaN / inf / thin transaction histories
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.models import SanctionedAddress
from src.risk.features import (
    EVIDENCE_BEHAVIORAL,
    EVIDENCE_HIGH,
    EVIDENCE_LIMITED,
    FeatureExtractor,
)
from src.risk.ml_scoring import MLAnomalyDetector, RiskPrediction
from src.risk.scoring import RiskScorer
from src.risk.synthetic_data import generate_dataset

WALLET = "0xWALLET"


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------
class _StubDetector:
    """Detector double that returns a controlled RiskPrediction.

    Lets us drive the fusion logic deterministically without depending on the
    exact magnitude of synthetic anomaly scores.
    """

    def __init__(self, anomaly_score, is_anomalous, sufficient_history=True,
                 findings=None, data_completeness=1.0):
        self.is_ready = True
        self._score = anomaly_score
        self._anom = is_anomalous
        self._suff = sufficient_history
        self._findings = findings if findings is not None else (["signal"] if is_anomalous else [])
        self._dc = data_completeness

    def predict_risk(self, wallet_address, chain, transactions=None,
                     graph_features=None, features=None):
        return RiskPrediction(
            anomaly_score=self._score,
            is_anomalous=self._anom,
            findings=list(self._findings),
            evidence_quality=EVIDENCE_BEHAVIORAL,
            model_available=True,
            data_completeness=self._dc,
            sufficient_history=self._suff,
        )


@pytest.fixture()
def trained_detector(tmp_path):
    path = str(tmp_path / "risk_model.joblib")
    extractor = FeatureExtractor()
    dataset = generate_dataset(n_normal=50, n_anomalous=5, seed=11)
    rows = [extractor.extract(w, "ethereum", txs) for w, _, txs in dataset]
    det = MLAnomalyDetector(model_path=path, auto_load=False)
    det.train(rows, save=True)
    return det


def _add_sanction(db, address, chain="ethereum", sanction_type="OFAC"):
    db.add(
        SanctionedAddress(
            address=address.lower(),
            chain=chain,
            entity_name="Synthetic Entity",
            sanction_type=sanction_type,
            description="test",
            source="test",
            listed_date=datetime(2022, 1, 1),
        )
    )
    db.commit()


def _normal_txs(make_tx, base_time, n=12):
    return [
        make_tx("0xCP%d" % (i % 4), WALLET, 1.0 + 0.1 * i, base_time + timedelta(hours=6 * i))
        for i in range(n)
    ]


def _assert_score_range(result):
    assert 0 <= result["risk_score"] <= 100
    assert result["risk_level"] in ("low", "medium", "high", "critical")


def _assert_legacy_fields(result):
    for key in ("risk_score", "risk_level", "risk_factors", "factor_count",
                "description", "timestamp"):
        assert key in result


# ---------------------------------------------------------------------------
# 1. ML enabled + valid model
# ---------------------------------------------------------------------------
def test_ml_enabled_valid_model(db_session, trained_detector, make_tx, base_time):
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    _assert_legacy_fields(result)
    _assert_score_range(result)
    assert result["score_breakdown"]["ml_model_available"] is True
    for key in ("ml_anomaly_score", "known_risk_match", "known_risk_evidence",
                "behavioral_findings", "evidence_quality", "data_completeness",
                "score_breakdown"):
        assert key in result


# ---------------------------------------------------------------------------
# 2. ML disabled (settings flag off)
# ---------------------------------------------------------------------------
def test_ml_disabled(db_session, make_tx, base_time, monkeypatch):
    import src.risk.scoring as scoring_mod
    monkeypatch.setattr(scoring_mod.settings, "ML_RISK_ENABLED", False)
    scorer = RiskScorer(db_session)  # no detector; disabled => not lazy-loaded
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    _assert_legacy_fields(result)
    _assert_score_range(result)
    assert result["score_breakdown"]["ml_model_available"] is False
    assert result["ml_anomaly_score"] == 0.0
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0


# ---------------------------------------------------------------------------
# 3. Model file missing
# ---------------------------------------------------------------------------
def test_model_missing(db_session, tmp_path, make_tx, base_time):
    missing = MLAnomalyDetector(model_path=str(tmp_path / "nope.joblib"), auto_load=True)
    assert missing.is_ready is False
    scorer = RiskScorer(db_session, anomaly_detector=missing)
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    _assert_legacy_fields(result)
    _assert_score_range(result)
    assert result["score_breakdown"]["ml_model_available"] is False
    assert result["ml_anomaly_score"] == 0.0


# ---------------------------------------------------------------------------
# 4. Insufficient history => no confident ML finding / contribution
# ---------------------------------------------------------------------------
def test_insufficient_history(db_session, trained_detector, make_tx, base_time):
    txs = [make_tx("0xCP", WALLET, 1.0, base_time),
           make_tx(WALLET, "0xCP", 1.0, base_time + timedelta(hours=1))]
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    _assert_score_range(result)
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0
    assert result["evidence_quality"] == EVIDENCE_LIMITED
    assert result["behavioral_findings"] == []


# ---------------------------------------------------------------------------
# 5. Sanctions match + LOW ML anomaly -> sanctions dominate, ML suppressed
# ---------------------------------------------------------------------------
def test_sanctions_match_low_ml(db_session, make_tx, base_time):
    _add_sanction(db_session, WALLET)
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(20.0, False))
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    assert result["known_risk_match"] is True
    assert result["evidence_quality"] == EVIDENCE_HIGH
    assert result["risk_score"] >= RiskScorer.CRITICAL_THRESHOLD
    assert result["risk_level"] == "critical"
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0
    assert result["score_breakdown"]["adaptive_ml_factor"] == 0.0


# ---------------------------------------------------------------------------
# 6. Sanctions match + HIGH ML anomaly -> still critical, ML still suppressed
# ---------------------------------------------------------------------------
def test_sanctions_match_high_ml(db_session, make_tx, base_time):
    _add_sanction(db_session, WALLET)
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    assert result["known_risk_match"] is True
    assert result["risk_level"] == "critical"
    assert result["risk_score"] >= RiskScorer.CRITICAL_THRESHOLD
    # A confirmed sanctions match suppresses the behavioral contribution.
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0
    assert result["score_breakdown"]["adaptive_ml_factor"] == 0.0


# ---------------------------------------------------------------------------
# 7. High ML anomaly WITHOUT known-risk intelligence -> bounded contribution
# ---------------------------------------------------------------------------
def test_high_ml_without_known_risk(db_session):
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    assert result["known_risk_match"] is False
    sb = result["score_breakdown"]
    # No deterministic signal => full adaptive allowance, but still bounded.
    assert sb["adaptive_ml_factor"] == 1.0
    assert 0 < sb["ml_behavioral_contribution"] <= RiskScorer.ML_MAX_CONTRIBUTION
    # Behavioral anomaly alone cannot reach the high/critical band.
    assert result["risk_level"] in ("low", "medium")


# ---------------------------------------------------------------------------
# 8. Zero-value-heavy wallet
# ---------------------------------------------------------------------------
def test_zero_value_heavy_wallet(db_session, trained_detector, make_tx, base_time):
    txs = []
    for i in range(20):
        val = 0.0 if i % 5 < 3 else 0.25
        incoming = i % 2 == 0
        frm, to = ("0xCP", WALLET) if incoming else (WALLET, "0xCP")
        txs.append(make_tx(frm, to, val, base_time + timedelta(hours=i)))
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    _assert_score_range(result)
    _assert_legacy_fields(result)


# ---------------------------------------------------------------------------
# 9. Receive-only wallet (no outflow)
# ---------------------------------------------------------------------------
def test_receive_only_wallet(db_session, trained_detector, make_tx, base_time):
    txs = [make_tx("0xCP%d" % (i % 4), WALLET, 1.0 + i, base_time + timedelta(days=i))
           for i in range(8)]
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    _assert_score_range(result)
    _assert_legacy_fields(result)


# ---------------------------------------------------------------------------
# 10. Empty transaction history
# ---------------------------------------------------------------------------
def test_empty_transaction_history(db_session, trained_detector):
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=[])
    _assert_score_range(result)
    _assert_legacy_fields(result)
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0


# ---------------------------------------------------------------------------
# 11. NaN / inf transaction values must not crash
# ---------------------------------------------------------------------------
def test_nan_inf_values(db_session, trained_detector, make_tx, base_time):
    txs = [
        make_tx("0xCP", WALLET, float("nan"), base_time),
        make_tx("0xCP", WALLET, float("inf"), base_time + timedelta(hours=1)),
        make_tx(WALLET, "0xCP", float("-inf"), base_time + timedelta(hours=2)),
        make_tx("0xCP", WALLET, 1.0, base_time + timedelta(hours=3)),
        make_tx("0xCP", WALLET, 2.0, base_time + timedelta(hours=4)),
        make_tx(WALLET, "0xCP", 3.0, base_time + timedelta(hours=5)),
    ]
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    _assert_score_range(result)
    import math
    assert math.isfinite(result["ml_anomaly_score"])


# ---------------------------------------------------------------------------
# 12. Final score always within 0-100 across a batch of scenarios
# ---------------------------------------------------------------------------
def test_final_score_bounded_across_scenarios(db_session, trained_detector, make_tx, base_time):
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    scenarios = [
        None,
        [],
        _normal_txs(make_tx, base_time),
        [make_tx("0xCP", WALLET, 0.0, base_time) for _ in range(6)],
    ]
    for txs in scenarios:
        result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
        _assert_score_range(result)


# ---------------------------------------------------------------------------
# 13. Legacy fields remain present (also with a high-ML stub)
# ---------------------------------------------------------------------------
def test_legacy_fields_present(db_session):
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(95.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    _assert_legacy_fields(result)
    assert isinstance(result["risk_factors"], list)
    assert result["factor_count"] == len(result["risk_factors"])


# ---------------------------------------------------------------------------
# 14. Incompatible 17-feature model is rejected (schema guard)
# ---------------------------------------------------------------------------
def test_incompatible_17_feature_model_rejected(db_session, trained_detector, make_tx, base_time):
    import joblib

    path = str(trained_detector.model_path)
    bundle = joblib.load(path)
    # Re-introduce a 17th feature name to simulate a stale model bundle.
    bundle["feature_names"] = list(bundle["feature_names"]) + ["largest_outflow_ratio"]
    joblib.dump(bundle, path)

    det = MLAnomalyDetector(model_path=path, auto_load=True)
    assert det.is_ready is False  # refused

    scorer = RiskScorer(db_session, anomaly_detector=det)
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    _assert_score_range(result)
    assert result["score_breakdown"]["ml_model_available"] is False


# ---------------------------------------------------------------------------
# 15. ML anomaly is never treated as proof of illicit activity
# ---------------------------------------------------------------------------
def test_ml_anomaly_not_treated_as_illicit(db_session):
    # Maximum behavioral anomaly, no deterministic intelligence at all.
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    assert result["known_risk_match"] is False
    assert result["evidence_quality"] != EVIDENCE_HIGH
    # Cannot reach high/critical purely from behavior.
    assert result["risk_level"] in ("low", "medium")
    assert result["risk_score"] < RiskScorer.HIGH_THRESHOLD
    # The behavioral factor uses neutral, investigative language with an
    # explicit disclaimer rather than an assertive illicit-activity claim.
    behav = [f for f in result["risk_factors"] if f.get("type") == "behavioral_anomaly"]
    assert behav, "expected a behavioral_anomaly factor"
    desc = behav[0]["description"].lower()
    assert "investigative signal" in desc
    assert "not evidence of illicit activity" in desc  # explicit disclaimer
    # Must not make an assertive illicit/criminal claim.
    for banned in ("is illicit", "is criminal", "confirmed money laundering",
                   "ransomware", "sanctioned wallet", "proven"):
        assert banned not in desc


# ---------------------------------------------------------------------------
# Adaptive fusion: deterministic strength tapers the ML contribution
# ---------------------------------------------------------------------------
def test_adaptive_factor_tapers_with_deterministic_strength(db_session, make_tx, base_time):
    # Bursty identical-amount transactions trigger rule-based heuristics,
    # producing a non-zero deterministic score that should shrink the ML
    # allowance relative to the no-deterministic case.
    bursty = [make_tx(("0xCP" if i % 2 else WALLET), (WALLET if i % 2 else "0xCP"),
                      1.0, base_time + timedelta(seconds=30 * i)) for i in range(15)]
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))

    with_det = scorer.calculate_risk_score(WALLET, "ethereum", bursty)
    without_det = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)

    assert with_det["score_breakdown"]["deterministic_score"] > 0
    assert without_det["score_breakdown"]["adaptive_ml_factor"] == 1.0
    assert (with_det["score_breakdown"]["adaptive_ml_factor"]
            < without_det["score_breakdown"]["adaptive_ml_factor"])
    assert (with_det["score_breakdown"]["ml_behavioral_contribution"]
            < RiskScorer.ML_MAX_CONTRIBUTION)


# ---------------------------------------------------------------------------
# Backward-compat aliases still present in score_breakdown
# ---------------------------------------------------------------------------
def test_score_breakdown_backcompat_keys(db_session, trained_detector, make_tx, base_time):
    scorer = RiskScorer(db_session, anomaly_detector=trained_detector)
    result = scorer.calculate_risk_score(WALLET, "ethereum", _normal_txs(make_tx, base_time))
    sb = result["score_breakdown"]
    for key in ("behavioral_contribution", "ml_behavioral_contribution",
                "deterministic_score", "adaptive_ml_factor", "final_score",
                "known_risk_floor_applied", "ml_model_available",
                "max_ml_contribution"):
        assert key in sb
    assert sb["behavioral_contribution"] == sb["ml_behavioral_contribution"]
    assert sb["final_score"] == result["risk_score"]


# ---------------------------------------------------------------------------
# Explainability: the breakdown is fully additive
# ---------------------------------------------------------------------------
def test_breakdown_is_additive_no_floor(db_session):
    # High ML, no deterministic signal, no sanctions.
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    sb = result["score_breakdown"]
    # rule_based == deterministic component (pre-ML), never reduced by ML/cap.
    assert sb["rule_based"] == sb["deterministic_score"]
    # fused == deterministic + ml (point 2 identity).
    assert sb["fused_score"] == sb["deterministic_score"] + sb["ml_behavioral_contribution"]
    # no sanctions floor here.
    assert sb["sanctions_floor_adjustment"] == 0
    # final == clip(fused + floor).
    assert sb["final_score"] == min(100, max(0, sb["fused_score"] + sb["sanctions_floor_adjustment"]))
    assert sb["clipped"] is False
    assert result["risk_score"] == sb["final_score"]


def test_rule_based_reports_deterministic_even_when_sanctioned(db_session, make_tx, base_time):
    _add_sanction(db_session, WALLET, sanction_type="OFAC")   # severity 90
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    txs = [make_tx("0xCP", WALLET, 1.0, base_time + timedelta(days=i)) for i in range(3)]
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    sb = result["score_breakdown"]
    # rule_based must show the actual deterministic component, not None.
    assert sb["rule_based"] == sb["deterministic_score"]
    assert sb["deterministic_score"] >= 90            # OFAC severity
    assert sb["known_risk_floor_applied"] is True
    assert sb["ml_behavioral_contribution"] == 0      # ML suppressed by sanctions
    # 90 already >= 80 floor, so no floor adjustment needed.
    assert sb["sanctions_floor_adjustment"] == 0
    assert result["risk_score"] >= RiskScorer.CRITICAL_THRESHOLD


def test_low_severity_sanction_floor_adjustment_is_explicit(db_session, make_tx, base_time):
    # "fraud" severity is 70 (< CRITICAL 80): the floor must raise it to 80
    # and the breakdown must show that +10 explicitly (fully additive).
    _add_sanction(db_session, WALLET, sanction_type="fraud")
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    txs = [make_tx("0xCP", WALLET, 1.0, base_time + timedelta(days=i)) for i in range(3)]
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    sb = result["score_breakdown"]
    assert sb["deterministic_score"] == 70
    assert sb["ml_behavioral_contribution"] == 0
    assert sb["fused_score"] == 70
    assert sb["sanctions_floor_adjustment"] == 10
    assert sb["final_score"] == 80
    # Fully additive identity, including the floor.
    assert (sb["deterministic_score"] + sb["ml_behavioral_contribution"]
            + sb["sanctions_floor_adjustment"]) == sb["final_score"]
    assert result["risk_level"] == "critical"


def test_ml_contribution_equals_max_when_maximal(db_session):
    # Maximal anomaly + zero deterministic => exactly ML_MAX_CONTRIBUTION.
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    assert result["score_breakdown"]["ml_behavioral_contribution"] == RiskScorer.ML_MAX_CONTRIBUTION


def test_ml_zero_below_anomaly_threshold(db_session):
    # Just below the notable threshold => no contribution.
    below = RiskScorer.ML_ANOMALY_THRESHOLD - 0.1
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(below, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=None)
    assert result["score_breakdown"]["ml_behavioral_contribution"] == 0


def test_ml_zero_when_deterministic_at_or_above_high_threshold(db_session, make_tx, base_time):
    # Mixer keyword + bursty identical amounts push the deterministic score to
    # or above HIGH_THRESHOLD, which must zero the adaptive ML allowance.
    txs = [make_tx(WALLET, "0xtornado_pool", 1.0, base_time + timedelta(seconds=30 * i))
           for i in range(15)]
    scorer = RiskScorer(db_session, anomaly_detector=_StubDetector(100.0, True))
    result = scorer.calculate_risk_score(WALLET, "ethereum", txs)
    sb = result["score_breakdown"]
    assert sb["deterministic_score"] >= RiskScorer.HIGH_THRESHOLD
    assert sb["adaptive_ml_factor"] == 0.0
    assert sb["ml_behavioral_contribution"] == 0

