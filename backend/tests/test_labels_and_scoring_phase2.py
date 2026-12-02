"""Tests for Phase 2 labels, score clipping, OFAC weight, and in-sample ML detection."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from src.api.routes.analysis import _risk_assessment_block
from src.blockchain.base import Transaction
from src.models import SanctionedAddress
from src.risk.scoring import RiskScorer, get_ml_training_addresses


RONIN_EXPLOITER = "0x098B716B8Aaf21512996dC57EB0615e2383E2f96"
UNSEEN_WALLET = "0x1111111111111111111111111111111111111111"
OTHER_SANCTIONED = "0x2222222222222222222222222222222222222222"


def _add_sanction(db, address: str, sanction_type: str = "OFAC", entity_name: str = "LAZARUS GROUP"):
    db.add(
        SanctionedAddress(
            address=address.lower(),
            chain="ethereum",
            entity_name=entity_name,
            sanction_type=sanction_type,
            source="OFAC SDN",
        )
    )
    db.commit()


def test_training_registry_contains_ronin_and_not_unseen_wallet():
    addrs = get_ml_training_addresses()
    assert RONIN_EXPLOITER.lower() in addrs
    assert UNSEEN_WALLET.lower() not in addrs


def test_clipped_flag_and_raw_sum_when_factors_exceed_100(db_session):
    _add_sanction(db_session, RONIN_EXPLOITER, sanction_type="OFAC", entity_name="LAZARUS GROUP")
    _add_sanction(db_session, OTHER_SANCTIONED, sanction_type="OFAC", entity_name="LAZARUS GROUP 2")

    now = datetime(2022, 3, 23, 14, 0, 0)
    txs = [
        Transaction(
            tx_hash=f"0xtx{i}",
            from_address=RONIN_EXPLOITER.lower(),
            to_address=OTHER_SANCTIONED if i == 0 else f"0x00000000000000000000000000000000000000{i:02x}",
            value=50.0,
            timestamp=now + timedelta(minutes=i * 5),
            block_number=14442780 + i,
            confirmations=10,
            fee=0.002,
            status="confirmed",
            asset="ETH",
            tx_type="normal",
        )
        for i in range(5)
    ]

    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(
        wallet_address=RONIN_EXPLOITER,
        chain="ethereum",
        transactions=txs,
        connected_addresses=[OTHER_SANCTIONED],
        hop_map={RONIN_EXPLOITER.lower(): 0, OTHER_SANCTIONED: 1},
        wallet_balance=0.1,
    )

    assert result["risk_score"] == 100
    sb = result["score_breakdown"]
    # OFAC (+95) + risky_associations (+40) + rapid_balance_depletion (+25) + rapid_movement (+10) > 100
    assert sb["raw_factor_sum"] > 100
    assert sb["deterministic_score"] == 100
    assert sb["clipped"] is True
    assert sb["final_score"] == 100
    assert result["ml_in_training_set"] is True
    assert sb["ml_in_training_set"] is True

    # Verify OFAC weight is +95
    ofac_factors = [f for f in result["risk_factors"] if f["type"] == "sanctioned_address"]
    assert len(ofac_factors) == 1
    assert ofac_factors[0]["score"] == 95


def test_non_sanctioned_raw_factors_over_100_with_adaptive_factor_matches_pre_phase2(
    db_session, monkeypatch
):
    """Non-sanctioned wallet with raw deterministic factors > 100 and adaptive_factor > 0.

    Verifies that `deterministic_score` is capped to 100 BEFORE the ML blend so
    `adaptive_ml_factor`, `ml_behavioral_contribution`, and `final_score` are
    identical to pre-Phase-2 behavior, while `raw_factor_sum` and `clipped`
    still report the uncapped sum for UI display.
    """
    _add_sanction(db_session, OTHER_SANCTIONED, sanction_type="OFAC", entity_name="LAZARUS GROUP")

    class _FakeAnomalyDetector:
        is_ready = True
        extractor = None

        def predict_risk(self, **_kwargs):
            return SimpleNamespace(
                anomaly_score=95.0,
                is_anomalous=True,
                sufficient_history=True,
                findings=["synthetic anomaly"],
                data_completeness=1.0,
            )

    now = datetime(2024, 6, 1, 12, 0, 0)
    # Tornado Cash Router (direct 1-hop mixer: +45) + rapid balance depletion (+25)
    # + rapid movement (+10) + 1-hop risky association (+40) = 120 raw > 100
    tornado_router = "0xd90e2f925da726b50c4ed8d0fb90ad053324f31b"
    txs = [
        Transaction(
            tx_hash=f"0xns{i}",
            from_address=UNSEEN_WALLET.lower(),
            to_address=(
                tornado_router
                if i < 2
                else OTHER_SANCTIONED
                if i == 2
                else f"0x00000000000000000000000000000000000001{i:02x}"
            ),
            value=60.0,
            timestamp=now + timedelta(minutes=i * 4),
            block_number=20000000 + i,
            confirmations=10,
            fee=0.002,
            status="confirmed",
            asset="ETH",
            tx_type="normal",
        )
        for i in range(6)
    ]

    scorer = RiskScorer(
        db_session,
        anomaly_detector=_FakeAnomalyDetector(),
        supervised_model=None,
    )
    # Raise HIGH_THRESHOLD above 100 specifically so adaptive_factor > 0 even
    # at deterministic_score == 100 (default HIGH_THRESHOLD=60 clamps adaptive_factor
    # to 0 for any deterministic_score >= 60).
    monkeypatch.setattr(scorer, "HIGH_THRESHOLD", 150)

    result = scorer.calculate_risk_score(
        wallet_address=UNSEEN_WALLET,
        chain="ethereum",
        transactions=txs,
        connected_addresses=[OTHER_SANCTIONED, tornado_router],
        hop_map={UNSEEN_WALLET.lower(): 0, OTHER_SANCTIONED: 1, tornado_router: 1},
        wallet_balance=0.05,
    )

    assert result["known_risk_match"] is False
    sb = result["score_breakdown"]
    assert sb["raw_factor_sum"] > 100
    # Pre-Phase-2 contract: deterministic_score is capped at 100 before ML blend
    assert sb["deterministic_score"] == 100
    expected_adaptive = round(1.0 - 100.0 / 150.0, 3)  # 0.333 (would be < 0.20 if uncapped)
    assert sb["adaptive_ml_factor"] == expected_adaptive
    assert sb["adaptive_ml_factor"] > 0.0
    assert sb["ml_behavioral_contribution"] > 0
    assert sb["fused_score"] == 100 + sb["ml_behavioral_contribution"]
    assert sb["clipped"] is True
    assert result["risk_score"] == 100
    assert sb["final_score"] == 100


def test_unseen_wallet_has_ml_in_training_set_false(db_session):
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(
        wallet_address=UNSEEN_WALLET,
        chain="ethereum",
        transactions=[],
    )
    assert result["ml_in_training_set"] is False
    assert result["score_breakdown"]["ml_in_training_set"] is False
    assert result["score_breakdown"]["clipped"] is False


def test_risk_assessment_block_propagates_ml_in_training_set():
    fake_analysis = SimpleNamespace(
        risk_score=100,
        risk_level="critical",
        risk_factors=[{"type": "sanctioned_address", "score": 95}],
        risk_assessment={
            "ml_in_training_set": True,
            "known_risk_match": True,
            "score_breakdown": {"clipped": True, "raw_factor_sum": 203, "final_score": 100},
        },
    )
    block = _risk_assessment_block(fake_analysis)
    assert block is not None
    assert block["ml_in_training_set"] is True
    assert block["score_breakdown"]["clipped"] is True
    assert block["score_breakdown"]["raw_factor_sum"] == 203
