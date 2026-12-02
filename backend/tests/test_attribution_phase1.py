"""Tests for Phase 1 attribution correctness fixes."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from scripts.vasp_seed_data import ETHEREUM_VASPS
from src.attribution import AttributionService
from src.attribution.scoring import ConfidenceScorer
from src.attribution.tracer import TransactionPath
from src.attribution.vasp_matcher import VASPMatch
from src.blockchain.base import WalletInfo


BINANCE_20 = "0x4976a4a02f38326660d17bf34b431dc6e2eb2327"
RONIN_EXPLOITER = "0x098b716b8aaf21512996dc57eb0615e2383e2f96"


def _make_match(address_type: str = "hot_wallet", confidence: float = 90.0, days_ago: int = 92) -> VASPMatch:
    return VASPMatch(
        vasp_name="Binance",
        vasp_type="exchange",
        matched_address=BINANCE_20,
        address_type=address_type,
        cluster_id="binance_ethereum",
        cluster_confidence=confidence,
        source="public_labels_seed",
        verified=True,
        last_verified=datetime.utcnow() - timedelta(days=days_ago),
    )


def _make_path(direction: str = "incoming", value: float = 1.0569) -> TransactionPath:
    nodes = [BINANCE_20, RONIN_EXPLOITER] if direction == "incoming" else [RONIN_EXPLOITER, BINANCE_20]
    return TransactionPath(
        source_address=RONIN_EXPLOITER,
        destination_address=BINANCE_20,
        hops=1,
        path=nodes,
        transactions=[],
        total_value=value,
        last_transaction_time=datetime(2022, 3, 23, 13, 16, 57),
        direction=direction,
    )


def test_binance_20_seed_is_hot_wallet():
    matches = [row for row in ETHEREUM_VASPS if row[0].lower() == BINANCE_20]
    assert len(matches) == 1
    addr, name, addr_type, confidence, verified = matches[0]
    assert name == "Binance"
    assert addr_type == "hot_wallet"
    assert confidence == 90
    assert verified is True


def test_address_type_bonus_is_percentage_points_and_direction_aware():
    scorer = ConfidenceScorer()
    assert scorer._calculate_address_type_bonus("deposit", "outgoing") == 5.0
    assert scorer._calculate_address_type_bonus("hot_wallet", "outgoing") == 4.0
    assert scorer._calculate_address_type_bonus("cold_wallet", "outgoing") == 2.5

    assert scorer._calculate_address_type_bonus("hot_wallet", "incoming") == 4.0
    assert scorer._calculate_address_type_bonus("cold_wallet", "incoming") == 0.0
    assert scorer._calculate_address_type_bonus("deposit", "incoming") == 0.0


def test_confidence_scorer_test_wallet_incoming_hot_wallet():
    scorer = ConfidenceScorer()
    result = scorer.calculate_confidence(
        vasp_match=_make_match(address_type="hot_wallet", confidence=90.0, days_ago=92),
        path=_make_path(direction="incoming", value=1.0569),
        transaction_amount=1.0569,
        wallet_age_days=None,
    )
    # 90 * 0.90 * 0.98 * 0.95 * 1.0 + 4.0 = 75.411 + 4.0 = 79.411
    assert round(result.confidence_score, 2) == 79.41
    assert result.confidence_level == "high"
    assert result.factors["address_type"]["score"] == 4.0
    assert result.factors["address_type"]["direction"] == "incoming"


def test_confidence_scorer_no_cold_wallet_bonus_on_incoming_path():
    scorer = ConfidenceScorer()
    result = scorer.calculate_confidence(
        vasp_match=_make_match(address_type="cold_wallet", confidence=90.0, days_ago=92),
        path=_make_path(direction="incoming", value=1.0569),
        transaction_amount=1.0569,
        wallet_age_days=None,
    )
    # 90 * 0.90 * 0.98 * 0.95 + 0.0 = 75.411
    assert round(result.confidence_score, 2) == 75.41
    assert result.factors["address_type"]["score"] == 0.0


def test_build_result_emits_vasp_address_direction_and_deposit_alias():
    svc = AttributionService(MagicMock())
    scorer = ConfidenceScorer()
    attr = scorer.calculate_confidence(
        vasp_match=_make_match("hot_wallet"),
        path=_make_path("incoming", 1.0569),
        transaction_amount=1.0569,
    )
    wallet_info = WalletInfo(
        address=RONIN_EXPLOITER,
        chain="ethereum",
        balance=101.80892499,
        tx_count=734,
        first_seen=None,
        last_active=None,
    )
    res = svc._build_result(
        wallet_address=RONIN_EXPLOITER,
        chain="ethereum",
        wallet_info=wallet_info,
        attribution=attr,
        analysis_time=1.2,
    )
    a = res["attribution"]
    assert a["vasp_address"] == BINANCE_20
    assert a["deposit_address"] == BINANCE_20  # deprecated alias preserved
    assert a["direction"] == "incoming"


def test_hop0_attribution_with_deposit_bonus_never_exceeds_100():
    scorer = ConfidenceScorer()
    deposit_match = _make_match(address_type="deposit", confidence=100.0, days_ago=1)

    # Direct match (path=None -> base 100.0 + deposit bonus +5.0 -> clamped to 100.0)
    direct_result = scorer.calculate_confidence(
        vasp_match=deposit_match,
        path=None,
        transaction_amount=50.0,
        wallet_age_days=400,
    )
    assert direct_result.confidence_score == 100.0
    assert direct_result.confidence_score <= 100.0
    assert direct_result.confidence_level == "very_high"
    assert direct_result.factors["address_type"]["score"] == 5.0

    # Explicit 0-hop path -> same 100.0 clamp
    hop0_path = TransactionPath(
        source_address=BINANCE_20,
        destination_address=BINANCE_20,
        hops=0,
        path=[BINANCE_20],
        transactions=[],
        total_value=50.0,
        last_transaction_time=datetime.utcnow(),
        direction="outgoing",
    )
    hop0_result = scorer.calculate_confidence(
        vasp_match=deposit_match,
        path=hop0_path,
        transaction_amount=50.0,
        wallet_age_days=400,
    )
    assert hop0_result.confidence_score == 100.0
    assert hop0_result.confidence_score <= 100.0
    assert hop0_result.confidence_level == "very_high"
