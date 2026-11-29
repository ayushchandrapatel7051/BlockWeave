"""Tests for Ethereum-focused threat intelligence, noise filtering,
exploit heuristics, multi-hop taint, and verified VASP protection.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.blockchain.base import Transaction
from src.models import SanctionedAddress, VASPCluster
from src.risk.eth_intelligence import (
    ETHEREUM_MIXER_CONTRACTS,
    filter_noise_transactions,
    is_dust_eth_tx,
    is_spam_token_symbol,
    lookup_mixer,
)
from src.risk.features import ETH_BEHAVIORAL_FEATURES, FeatureExtractor
from src.risk.scoring import RiskScorer
from src.risk.supervised import SUPERVISED_FEATURES

BASE = datetime(2026, 10, 30, 6, 0, 0)
WALLET = "0x5227f603c1ee34ce3c06efe6477003bdfccb2f8c"


def _eth_tx(
    frm: str,
    to: str,
    value: float,
    ts: datetime,
    *,
    asset: str = "ETH",
    tx_type: str = "normal",
    status: str = "success",
) -> Transaction:
    return Transaction(
        tx_hash=f"0x{abs(hash((frm, to, value, ts, asset, tx_type))) % (10**16):016x}",
        from_address=frm,
        to_address=to,
        value=value,
        timestamp=ts,
        block_number=21_000_000,
        fee=0.002 if tx_type == "normal" else 0.0,
        confirmations=10,
        status=status,
        asset=asset,
        tx_type=tx_type,
    )


def test_real_tornado_cash_contract_detected(db_session):
    tornado_100 = "0xa160cdab225685da1d56aa342ad8841c3b53f291"
    assert lookup_mixer(tornado_100) == "Tornado Cash: 100 ETH Pool"

    txs = [
        _eth_tx(WALLET, tornado_100, 100.0, BASE),
        _eth_tx(WALLET, tornado_100, 100.0, BASE + timedelta(minutes=5)),
    ]
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(WALLET, "ethereum", transactions=txs)
    mixer_factors = [f for f in result["risk_factors"] if f["type"] == "mixer_usage"]
    assert mixer_factors
    assert mixer_factors[0]["score"] >= 45
    assert "Tornado Cash" in mixer_factors[0]["description"]


def test_dust_and_phishing_token_filtering():
    dust = _eth_tx("0xspammer", WALLET, 1e-18, BASE)
    fake_usdt = _eth_tx("0xspammer", WALLET, 1.0, BASE, asset="USDT解冻TG : usdtbtcb", tx_type="erc20")
    fake_eth_erc20 = _eth_tx("0xspammer", WALLET, 195460.0, BASE, asset="ETH", tx_type="erc20")
    cyrillic_eth = _eth_tx("0xspammer", WALLET, 100.0, BASE, asset="Е⁯ΤН⁯", tx_type="erc20")
    real_eth = _eth_tx(WALLET, "0x03b0ee5d00000000000000000000000000000001", 17260.0, BASE)
    real_usdt = _eth_tx(WALLET, "0x03b0ee5d00000000000000000000000000000001", 5_000_000.0, BASE, asset="USDT", tx_type="erc20")

    assert is_dust_eth_tx(dust)
    assert is_spam_token_symbol("USDT解冻TG : usdtbtcb")
    assert is_spam_token_symbol("Е⁯ΤН⁯")
    assert not is_spam_token_symbol("USDT")

    clean, dropped = filter_noise_transactions(
        [dust, fake_usdt, fake_eth_erc20, cyrillic_eth, real_eth, real_usdt]
    )
    assert dropped == 4
    assert len(clean) == 2


def test_zero_day_exploiter_scores_critical_without_sanctions_entry(db_session):
    """Even if an exploiter is NOT yet in SanctionedAddress, realistic heist
    behavior (dust flood + massive ETH sweep + near-zero residual balance +
    gas-seeding fan-out + huge ERC-20 drain) must still score high/critical.
    """
    txs = []
    # 120 post-hack dusting spam transactions
    for i in range(120):
        txs.append(_eth_tx(f"0xspam{i:036x}", WALLET, 1e-12, BASE + timedelta(days=10, minutes=i)))
    # Actual heist outflows (19,260 ETH in 4 hours + round 0.5 ETH gas seeding)
    txs.append(_eth_tx(WALLET, "0x03b0ee5d00000000000000000000000000000001", 17260.0, BASE + timedelta(hours=4)))
    txs.append(_eth_tx(WALLET, "0x8532fa1400000000000000000000000000000002", 2000.0, BASE + timedelta(hours=1)))
    for i in range(6):
        txs.append(_eth_tx(WALLET, f"0xmule{i:036x}", 0.5, BASE + timedelta(minutes=10 * i)))
    # Large multi-asset ERC-20 drain + burn/bridge-lock
    txs.append(_eth_tx(WALLET, "0x03b0ee5d00000000000000000000000000000001", 50_000_000.0, BASE + timedelta(hours=2), asset="USDT", tx_type="erc20"))
    txs.append(_eth_tx(WALLET, "0x0000000000000000000000000000000000000000", 1900.0, BASE + timedelta(hours=3), asset="PAXG", tx_type="erc20"))

    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(
        WALLET,
        "ethereum",
        transactions=txs,
        wallet_balance=0.0026,
    )
    assert result["known_risk_match"] is False
    assert result["risk_score"] >= RiskScorer.CRITICAL_THRESHOLD
    assert result["risk_level"] == "critical"
    factor_types = {f["type"] for f in result["risk_factors"]}
    assert "rapid_balance_depletion" in factor_types
    assert "high_value_dispersal" in factor_types
    assert "large_erc20_token_drain" in factor_types


def test_verified_vasp_is_not_falsely_flagged(db_session):
    VASPCluster.__table__.create(db_session.get_bind(), checkfirst=True)
    binance14 = "0x28c6c06298d514db089934071355e5743bf21d60"
    db_session.add(
        VASPCluster(
            vasp_name="Binance",
            vasp_type="exchange",
            chain="ethereum",
            address=binance14,
            address_type="hot_wallet",
            confidence=95,
            verified=True,
        )
    )
    db_session.commit()

    txs = [
        _eth_tx(binance14, f"0xuser{i:036x}", 10.0, BASE + timedelta(seconds=15 * i))
        for i in range(30)
    ]
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(binance14, "ethereum", transactions=txs, wallet_balance=100.0)
    assert result["risk_score"] == 0
    assert result["risk_level"] == "low"


def test_multihop_taint_scoring_and_graph_features(db_session):
    bad_addr = "0x098b716b8aaf21512996dc57eb0615e2383e2f96"
    db_session.add(
        SanctionedAddress(
            address=bad_addr,
            chain="ethereum",
            entity_name="LAZARUS GROUP",
            sanction_type="OFAC",
            source="OFAC SDN",
        )
    )
    db_session.commit()

    hop_map = {
        WALLET: 0,
        "0x1111111111111111111111111111111111111111": 1,
        bad_addr: 2,
    }
    txs = [_eth_tx(WALLET, "0x1111111111111111111111111111111111111111", 1.0, BASE)]
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    result = scorer.calculate_risk_score(
        WALLET, "ethereum", transactions=txs, hop_map=hop_map
    )
    assoc = [f for f in result["risk_factors"] if f["type"] == "risky_associations"]
    assert assoc
    assert assoc[0]["details"]["min_hop"] == 2
    assert result["graph_features"]["min_hop_to_risky_address"] == 2
    assert result["graph_features"]["two_hop_unique_addresses"] == 2


def test_eth_behavioral_features_in_supervised_vector():
    for name in ETH_BEHAVIORAL_FEATURES:
        assert name in SUPERVISED_FEATURES

    txs = [
        _eth_tx("0xspammer", WALLET, 1e-12, BASE),
        _eth_tx(WALLET, "0xdest", 10.0, BASE + timedelta(hours=1), status="success"),
        _eth_tx(WALLET, "0xdest", 0.0, BASE + timedelta(hours=2), status="failed"),
        _eth_tx(WALLET, "0xdest", 5000.0, BASE + timedelta(hours=3), asset="USDT", tx_type="erc20"),
        _eth_tx("0xcontract", WALLET, 1.0, BASE + timedelta(hours=4), tx_type="internal"),
    ]
    wf = FeatureExtractor().extract(WALLET, "ethereum", txs)
    assert wf.dust_tx_ratio == pytest.approx(0.2)
    assert wf.failed_tx_ratio == pytest.approx(0.2)
    assert wf.erc20_tx_ratio == pytest.approx(0.2)
    assert wf.internal_tx_ratio == pytest.approx(0.2)
    assert wf.unique_token_count == 1
    assert wf.round_amount_ratio == pytest.approx(1.0)
