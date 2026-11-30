"""Tests for Phase 4 bounded hop-2 exposure scan and risk scoring."""
import inspect
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from src.attribution.tracer import TransactionTracer
from src.blockchain.base import Transaction
from src.models import SanctionedAddress, VASPCluster
from src.risk.hop2_scanner import Hop2ExposureScanner, select_top_outgoing_counterparties
from src.risk.scoring import RiskScorer


TARGET = "0x098b716b8aaf21512996dc57eb0615e2383e2f96"
DISP_A = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
DISP_B = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
VASP_HOT = "0x4976a4a02f38326660d17bf34b431dc6e2eb2327"
TORNADO_100_ETH = "0xa160cdab225685da1d56aa342ad8841c3b53f291"
TORNADO_ROUTER = "0xd90e2f925da726b50c4ed8d0fb90ad053324f31b"
HOP2_SANCTIONED = "0xdddddddddddddddddddddddddddddddddddddddd"


def _tx(frm: str, to: str, value: float, tx_hash: str = "0x1", tx_type: str = "normal", asset: str = "ETH") -> Transaction:
    return Transaction(
        tx_hash=tx_hash,
        from_address=frm,
        to_address=to,
        value=value,
        timestamp=datetime(2022, 3, 24, 12, 0, 0),
        block_number=14450000,
        confirmations=100,
        fee=0.002,
        status="confirmed",
        asset=asset,
        tx_type=tx_type,
    )


class _MemCache:
    def __init__(self):
        self.store = {}

    def get(self, prefix, *args, **kwargs):
        return self.store.get((prefix, args))

    def set(self, prefix, value, ttl=None, *args, **kwargs):
        self.store[(prefix, args)] = value
        return True


def test_tracer_retains_early_break_at_nearest_vasp():
    src = inspect.getsource(TransactionTracer.trace_forward)
    assert "if depth >= best_hops:" in src
    assert "break" in src


def test_select_top_outgoing_counterparties_bounds_and_excludes():
    txs = [
        _tx(TARGET, f"0x00000000000000000000000000000000000000{i:02x}", float(i + 1), f"0x{i}")
        for i in range(40)
    ]
    txs.append(_tx(TARGET, VASP_HOT, 9999.0, "0xvasp"))
    txs.append(_tx(DISP_A, TARGET, 50000.0, "0xin"))  # incoming must be ignored

    top = select_top_outgoing_counterparties(TARGET, txs, top_n=10, exclude_addresses={VASP_HOT})
    assert len(top) == 10
    assert all(addr != VASP_HOT for addr, _ in top)
    assert top[0][1] == 40.0
    assert top[-1][1] == 31.0


@pytest.mark.asyncio
async def test_hop2_scanner_detects_tornado_and_sanctioned_and_uses_redis_cache(db_session):
    VASPCluster.__table__.create(db_session.get_bind(), checkfirst=True)
    db_session.add(
        VASPCluster(
            vasp_name="Binance",
            vasp_type="exchange",
            chain="ethereum",
            address=VASP_HOT,
            address_type="hot_wallet",
            confidence=90,
            verified=True,
        )
    )
    db_session.add(
        SanctionedAddress(
            address=HOP2_SANCTIONED,
            chain="ethereum",
            entity_name="LAZARUS HOP2 MULE",
            sanction_type="OFAC",
            source="OFAC SDN",
        )
    )
    db_session.commit()

    root_txs = [
        _tx(TARGET, DISP_A, 2018.0, "0x1"),
        _tx(TARGET, DISP_B, 500.0, "0x2"),
        _tx(TARGET, VASP_HOT, 5000.0, "0x3"),  # verified VASP must be skipped
    ]

    async def fake_get_txs(addr: str, limit: int = 100):
        a = addr.lower()
        if a == DISP_A:
            return [_tx(DISP_A, TORNADO_100_ETH, 100.0, "0xtc1"), _tx(DISP_A, TORNADO_ROUTER, 100.0, "0xtc2")]
        if a == DISP_B:
            return [_tx(DISP_B, HOP2_SANCTIONED, 499.0, "0xs1")]
        return []

    mock_api = AsyncMock()
    mock_api.get_transactions = AsyncMock(side_effect=fake_get_txs)
    cache = _MemCache()

    scanner = Hop2ExposureScanner(
        db_session,
        api=mock_api,
        cache=cache,
        top_n=25,
        tx_limit=100,
        min_delay_seconds=0.0,
    )

    # First scan: cache miss -> 2 API calls (DISP_A and DISP_B; VASP_HOT skipped)
    res1 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res1["api_calls"] == 2
    assert res1["cache_hits"] == 0
    assert len(res1["hop2_mixers"]) == 2
    assert any("Tornado Cash" in m["mixer_label"] for m in res1["hop2_mixers"])
    assert len(res1["hop2_sanctioned"]) == 1
    assert res1["hop2_sanctioned"][0]["sanctioned_address"] == HOP2_SANCTIONED

    # Second scan: full Redis cache hit -> 0 API calls
    res2 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res2["api_calls"] == 0
    assert res2["cache_hits"] == 2
    assert len(res2["hop2_mixers"]) == 2

    # Verify RiskScorer emits lower-weighted hop-2 factors
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    risk = scorer.calculate_risk_score(
        wallet_address=TARGET,
        chain="ethereum",
        transactions=root_txs,
        hop2_exposure=res1,
    )
    factors_by_type = {f["type"]: f for f in risk["risk_factors"]}
    assert "mixer_exposure_2hop" in factors_by_type
    assert "sanctioned_exposure_2hop" in factors_by_type
    assert 20 <= factors_by_type["mixer_exposure_2hop"]["score"] <= 30  # lower than hop-1 (40..65)
    assert 15 <= factors_by_type["sanctioned_exposure_2hop"]["score"] <= 25  # lower than hop-1 (40..55)
    assert "Tornado Cash" in factors_by_type["mixer_exposure_2hop"]["description"]
