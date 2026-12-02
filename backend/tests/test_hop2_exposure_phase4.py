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


@pytest.mark.asyncio
async def test_hop2_excludes_torn_token_and_governance_contracts(db_session):
    """Item 1: Hop-2 mixer matching counts only actual mixing contracts (Router/Proxy/pools),
    excluding TORN Token, Governance, and other non-mixing auxiliary contracts."""
    from src.risk.eth_intelligence import lookup_mixing_contract

    torn_token = "0x77777feddddffc19ff86db637967013e6c6a116c"
    tc_governance = "0x5efda50f22d34f262c29268506c5fa42cb56a1ce"
    tc_proxy = "0x722122df12d4e14e13ac3b6895a86e84145b6967"

    assert lookup_mixing_contract(torn_token) is None
    assert lookup_mixing_contract(tc_governance) is None
    assert lookup_mixing_contract(TORNADO_ROUTER) == "Tornado Cash: Router"
    assert lookup_mixing_contract(tc_proxy) == "Tornado Cash: Proxy"
    assert lookup_mixing_contract(TORNADO_100_ETH) == "Tornado Cash: 100 ETH Pool"

    # Even if TORN Token and Governance appear in SanctionedAddress, hop-2 must exclude them
    db_session.add(
        SanctionedAddress(
            address=torn_token,
            chain="ethereum",
            entity_name="Tornado Cash: TORN Token",
            sanction_type="OFAC",
            source="OFAC SDN",
        )
    )
    db_session.add(
        SanctionedAddress(
            address=tc_governance,
            chain="ethereum",
            entity_name="Tornado Cash: Governance",
            sanction_type="OFAC",
            source="OFAC SDN",
        )
    )
    db_session.commit()

    root_txs = [
        _tx(TARGET, DISP_A, 10.0, "0x10"),
        _tx(TARGET, DISP_B, 25.0, "0x11"),
    ]

    async def fake_get_txs(addr: str, limit: int = 1000):
        if addr.lower() == DISP_A:
            return [
                _tx(DISP_A, torn_token, 1.0, "0xt1"),
                _tx(DISP_A, tc_governance, 0.5, "0xt2"),
            ]
        if addr.lower() == DISP_B:
            return [_tx(DISP_B, tc_proxy, 10.0, "0xt3")]
        return []

    mock_api = AsyncMock()
    mock_api.is_contract = AsyncMock(return_value=False)
    mock_api.get_transactions = AsyncMock(side_effect=fake_get_txs)

    scanner = Hop2ExposureScanner(
        db_session,
        api=mock_api,
        cache=_MemCache(),
        min_delay_seconds=0.0,
    )
    res = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert len(res["hop2_mixers"]) == 1
    assert res["hop2_mixers"][0]["mixer_address"] == tc_proxy
    assert res["hop2_mixers"][0]["mixer_label"] == "Tornado Cash: Proxy"
    assert res["hop2_sanctioned"] == []


@pytest.mark.asyncio
async def test_hop2_skips_contracts_and_caches_contract_check(db_session):
    """Item 2a: Skip expanding hop-1 counterparties that are contracts (eth_getCode != '0x')
    and cache the contract check result."""
    contract_cp = "0xcccccccccccccccccccccccccccccccccccccccc"
    root_txs = [
        _tx(TARGET, contract_cp, 100.0, "0x20"),
        _tx(TARGET, DISP_A, 50.0, "0x21"),
    ]

    async def fake_is_contract(addr: str) -> bool:
        return addr.lower() == contract_cp

    async def fake_get_txs(addr: str, limit: int = 1000):
        if addr.lower() == DISP_A:
            return [_tx(DISP_A, TORNADO_ROUTER, 50.0, "0x22")]
        raise AssertionError(f"get_transactions must not be called for contract {addr}")

    mock_api = AsyncMock()
    mock_api.is_contract = AsyncMock(side_effect=fake_is_contract)
    mock_api.get_transactions = AsyncMock(side_effect=fake_get_txs)
    cache = _MemCache()

    scanner = Hop2ExposureScanner(
        db_session,
        api=mock_api,
        cache=cache,
        min_delay_seconds=0.0,
    )
    res1 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res1["skipped_contracts"] == 1
    assert res1["counterparties_scanned"] == 1
    assert len(res1["hop2_mixers"]) == 1
    assert res1["hop2_mixers"][0]["intermediate_address"] == DISP_A
    # 2 is_contract calls + 1 get_transactions call (contract_cp never fetched txs)
    assert res1["api_calls"] == 3
    assert mock_api.get_transactions.call_count == 1

    # Clear tx cache only — contract cache must still prevent calling is_contract again
    for k in list(cache.store.keys()):
        if k[0] == Hop2ExposureScanner.CACHE_PREFIX:
            del cache.store[k]

    mock_api.is_contract.reset_mock()
    mock_api.get_transactions.reset_mock()
    res2 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res2["skipped_contracts"] == 1
    assert mock_api.is_contract.call_count == 0
    assert mock_api.get_transactions.call_count == 1


@pytest.mark.asyncio
async def test_hop2_skips_high_fanout_counterparties(db_session):
    """Item 2b: Skip hop-1 counterparties whose fetched txs exceed max_fanout unique counterparties."""
    hub_cp = "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
    root_txs = [_tx(TARGET, hub_cp, 1.0, "0x30")]

    hub_txs = [
        _tx(hub_cp, f"0x100000000000000000000000000000000000{i:04x}", 0.01, f"0xh{i}")
        for i in range(505)
    ]
    hub_txs.append(_tx(hub_cp, TORNADO_ROUTER, 1.0, "0xh_mix"))

    mock_api = AsyncMock()
    mock_api.is_contract = AsyncMock(return_value=False)
    mock_api.get_transactions = AsyncMock(return_value=hub_txs)
    cache = _MemCache()

    scanner = Hop2ExposureScanner(
        db_session,
        api=mock_api,
        cache=cache,
        max_fanout=500,
        min_delay_seconds=0.0,
    )
    res1 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res1["skipped_high_fanout"] == 1
    assert res1["counterparties_scanned"] == 0
    assert res1["hop2_mixers"] == []

    # Second run hits cache -> 0 API calls, still skipped
    res2 = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res2["skipped_high_fanout"] == 1
    assert res2["api_calls"] == 0
    assert res2["cache_hits"] == 1
    assert res2["hop2_mixers"] == []


@pytest.mark.asyncio
async def test_hop2_parallelizes_across_configured_etherscan_keys(db_session, monkeypatch):
    """Item 4: Parallelise hop-2 scan across all configured Etherscan keys with KeyRateLimiter."""
    from src.blockchain.ethereum import EthereumAPI

    keys_seen = []
    root_txs = [
        _tx(TARGET, f"0x20000000000000000000000000000000000000{i:02x}", float(10 - i), f"0xp{i}")
        for i in range(6)
    ]

    async def fake_is_contract(self, addr: str) -> bool:
        keys_seen.append(self.api_key)
        return False

    async def fake_get_txs(self, addr: str, limit: int = 1000, offset: int = 0, sort: str = "desc"):
        keys_seen.append(self.api_key)
        return []

    monkeypatch.setattr(EthereumAPI, "is_contract", fake_is_contract)
    monkeypatch.setattr(EthereumAPI, "get_transactions", fake_get_txs)

    fake_keys = ["KEYAAAAAAAAAAAAAAAAAAAA1", "KEYBBBBBBBBBBBBBBBBBBBB2", "KEYCCCCCCCCCCCCCCCCCCCC3"]
    scanner = Hop2ExposureScanner(
        db_session,
        api=None,
        cache=_MemCache(),
        api_keys=fake_keys,
        key_rps=50.0,
    )
    res = await scanner.scan_wallet_hop2_exposure(TARGET, "ethereum", root_txs)
    assert res["keys_used"] == 3
    assert res["counterparties_scanned"] == 6
    assert set(keys_seen) == set(fake_keys)


def test_neo4j_connectivity_checked_once_and_cached_when_down(monkeypatch, caplog):
    """Item 5: Neo4j connectivity is checked once per process with timeout <= 2s;
    when down, logs a single warning and skips all subsequent graph operations."""
    import logging
    from unittest.mock import MagicMock
    from src.graph.store import Neo4jGraphStore

    created_drivers = []

    def fake_driver(uri, auth=None, **kwargs):
        created_drivers.append(kwargs)
        drv = MagicMock()
        drv.verify_connectivity.side_effect = ConnectionRefusedError("Connection refused")
        return drv

    monkeypatch.setattr("src.graph.store.GraphDatabase.driver", fake_driver)

    store = Neo4jGraphStore()
    with caplog.at_level(logging.WARNING):
        assert store.is_available() is False
        assert store.healthy() is False
        assert store.save_graph(TARGET, "ethereum", {"nodes": [{"address": TARGET}], "edges": []}) is False
        assert store.get_graph(TARGET, "ethereum") is None
        assert store.annotate_wallet_ml(TARGET, "ethereum", {"available": True}) is False
        rel = store.get_wallet_vasp_relationships(TARGET, "ethereum")
        assert rel == {"neo4j_available": False, "connected_vasps": [], "connected_vasp_count": 0}

    assert len(created_drivers) == 1
    assert created_drivers[0]["connection_timeout"] <= 2.0
    warn_msgs = [r.message for r in caplog.records if "Neo4j unavailable" in r.message]
    assert len(warn_msgs) == 1


def test_hop2_alone_cannot_raise_wallet_above_low_tier(db_session):
    """Hop-2 exposure factors are labelled 'exposure (2-hop) — not evidence of involvement'
    and cannot alone raise an otherwise 'low' wallet into 'medium' (>= 40) or higher."""
    clean_wallet = "0x1111111111111111111111111111111111111111"
    # Wallet with 25 pts of low-tier behavioral factors (< 40) or 0 pts
    hop2_heavy = {
        "scanned": True,
        "hop2_mixers": [
            {"intermediate_address": f"0x22222222222222222222222222222222222222{i:02x}", "value_sent_to_intermediate": 10.0, "mixer_address": TORNADO_ROUTER, "mixer_label": "Tornado Cash: Router"}
            for i in range(5)
        ],
        "hop2_sanctioned": [
            {"intermediate_address": DISP_B, "value_sent_to_intermediate": 5.0, "sanctioned_address": f"0x33333333333333333333333333333333333333{i:02x}", "entity_name": "SANCTIONED", "sanction_type": "OFAC"}
            for i in range(5)
        ],
        "api_calls": 10,
        "cache_hits": 0,
    }
    scorer = RiskScorer(db_session, anomaly_detector=None, supervised_model=None)
    # Without hop-2: score = 0 (low). With hop-2: +30 mixer + +25 sanctioned = 55 raw -> capped at 39 (low).
    res = scorer.calculate_risk_score(
        wallet_address=clean_wallet,
        chain="ethereum",
        transactions=[_tx(clean_wallet, DISP_A, 1.0, "0xc1")],
        hop2_exposure=hop2_heavy,
    )
    assert res["risk_level"] == "low"
    assert res["risk_score"] == RiskScorer.MEDIUM_THRESHOLD - 1  # 39
    assert res["score_breakdown"]["hop2_low_tier_capped"] is True

    by_type = {f["type"]: f for f in res["risk_factors"]}
    assert by_type["mixer_exposure_2hop"]["label"] == "Mixer exposure (2-hop) — not evidence of involvement"
    assert by_type["sanctioned_exposure_2hop"]["label"] == "Sanctioned exposure (2-hop) — not evidence of involvement"


def test_utc_timestamp_conversion_is_explicit_utc():
    """Unix epoch conversion must always produce UTC (never host local timezone)."""
    from src.utils.time_utils import format_utc_display, format_utc_iso, utc_from_timestamp

    # Ronin funding tx (Binance 20 -> Ronin, block 14442778): 1648041417 -> 2022-03-23T13:16:57Z
    dt_funding = utc_from_timestamp(1648041417)
    assert format_utc_iso(dt_funding) == "2022-03-23T13:16:57Z"
    assert format_utc_display(dt_funding) == "2022-03-23 13:16:57 UTC"

    # Ronin exploit tx (Ronin Bridge -> Ronin, block 14442835): 1648042149 -> 2022-03-23T13:29:09Z
    dt_exploit = utc_from_timestamp(1648042149)
    assert format_utc_iso(dt_exploit) == "2022-03-23T13:29:09Z"
    assert format_utc_display(dt_exploit) == "2022-03-23 13:29:09 UTC"
    assert int((dt_exploit - dt_funding).total_seconds()) == 732  # 12m 12s
