"""Measure cold/warm end-to-end analysis time for the Ronin exploiter wallet.

Benchmarks:
- Parallelized multi-key hop-2 scan (target: cold hop-2 < 5s for top-25)
- Contract check + fan-out filter + mixing-contracts-only matcher
- Neo4j once-per-process connectivity caching
"""
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR))
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)

from src.attribution import AttributionService
from src.blockchain.cache import BlockchainCache
from src.database.session import SessionLocal
from src.graph.store import get_graph_store
from src.risk.hop2_scanner import Hop2ExposureScanner, select_top_outgoing_counterparties
from src.risk.scoring import RiskScorer
from src.utils.config import settings

RONIN = "0x098B716B8Aaf21512996dC57EB0615e2383E2f96"
CHAIN = "ethereum"
OUT_PATH = Path(__file__).resolve().parent / "ronin_timing_results.json"


def clear_ronin_caches(cache: BlockchainCache, top_cps=None):
    """Delete Ronin wallet cache entries and its top-25 hop-2 tx + contract cache entries."""
    if not cache or not getattr(cache, "redis_client", None):
        return 0
    r = cache.redis_client
    deleted = 0
    for pat in (f"*{RONIN.lower()}*", f"*{RONIN}*"):
        keys = r.keys(pat)
        if keys:
            deleted += r.delete(*keys)
    if top_cps:
        for cp in top_cps:
            cp_l = cp.lower()
            k_tx = cache._generate_key(
                Hop2ExposureScanner.CACHE_PREFIX, CHAIN, cp_l, settings.RISK_HOP2_TX_LIMIT
            )
            k_c = cache._generate_key(
                Hop2ExposureScanner.CONTRACT_CACHE_PREFIX, CHAIN, cp_l
            )
            deleted += r.delete(k_tx, k_c)
    return deleted


async def run_once(db, hop2_enabled: bool):
    t_start = time.monotonic()
    attr_svc = AttributionService(db)
    t_attr0 = time.monotonic()
    result = await attr_svc.analyze_wallet(wallet_address=RONIN, chain=CHAIN, max_depth=3)
    t_attr = time.monotonic() - t_attr0

    trace_context = result.pop("_trace_context", None) or {}
    transactions = trace_context.get("root_transactions") or []
    wallet_info = result.get("wallet_info") or {}
    graph_obj = result.get("graph") or {}
    hop_map = trace_context.get("hop_map") or {
        n["address"].lower(): int(n.get("depth", 1))
        for n in (graph_obj.get("nodes") or [])
        if n.get("address")
    }
    connected_addresses = [
        addr for addr, hop in hop_map.items()
        if hop == 1 and addr != RONIN.lower()
    ]

    t_hop2 = 0.0
    hop2_exposure = None
    if hop2_enabled and transactions:
        t_h0 = time.monotonic()
        scanner = Hop2ExposureScanner(db)
        hop2_exposure = await scanner.scan_wallet_hop2_exposure(
            wallet_address=RONIN,
            chain=CHAIN,
            transactions=transactions,
            hop1_exclude=connected_addresses,
        )
        t_hop2 = time.monotonic() - t_h0

    t_risk0 = time.monotonic()
    risk_scorer = RiskScorer(db)
    risk = risk_scorer.calculate_risk_score(
        wallet_address=RONIN,
        chain=CHAIN,
        transactions=transactions,
        connected_addresses=connected_addresses,
        hop_map=hop_map,
        wallet_balance=wallet_info.get("balance"),
        hop2_exposure=hop2_exposure,
    )
    t_risk = time.monotonic() - t_risk0
    t_total = time.monotonic() - t_start

    scanner_tmp = Hop2ExposureScanner(db)
    verified_vasps = scanner_tmp._load_verified_vasps(CHAIN)
    top_cps = [
        cp for cp, _ in select_top_outgoing_counterparties(
            wallet_address=RONIN,
            transactions=transactions,
            top_n=settings.RISK_HOP2_TOP_N,
            exclude_addresses=verified_vasps,
        )
    ]

    mixer_2hop_factor = next(
        (f for f in risk.get("risk_factors", []) if f.get("type") == "mixer_exposure_2hop"),
        None,
    )

    return {
        "hop2_enabled": hop2_enabled,
        "neo4j_available": get_graph_store().is_available(),
        "attribution_trace_s": round(t_attr, 3),
        "hop2_scan_s": round(t_hop2, 3),
        "risk_score_s": round(t_risk, 3),
        "total_wall_clock_s": round(t_total, 3),
        "risk_score": risk["risk_score"],
        "raw_factor_sum": risk["score_breakdown"]["raw_factor_sum"],
        "hop2_keys_used": (hop2_exposure or {}).get("keys_used", 0),
        "hop2_api_calls": (hop2_exposure or {}).get("api_calls", 0),
        "hop2_cache_hits": (hop2_exposure or {}).get("cache_hits", 0),
        "hop2_cps_scanned": (hop2_exposure or {}).get("counterparties_scanned", 0),
        "hop2_skipped_contracts": (hop2_exposure or {}).get("skipped_contracts", 0),
        "hop2_skipped_high_fanout": (hop2_exposure or {}).get("skipped_high_fanout", 0),
        "hop2_mixers_count": len((hop2_exposure or {}).get("hop2_mixers", [])),
        "mixer_exposure_2hop_factor": mixer_2hop_factor,
        "top_cps": top_cps,
    }


async def main():
    db = SessionLocal()
    cache = BlockchainCache()
    results = {}

    # Reset Neo4j connectivity cache so run 1 measures the single startup probe
    get_graph_store().reset_connectivity_cache()

    # 1. Cold + Hop-2 OFF (also triggers single Neo4j connectivity check)
    clear_ronin_caches(cache)
    r_cold_off = await run_once(db, hop2_enabled=False)
    top_cps = r_cold_off.pop("top_cps")
    results["cold_hop2_off"] = r_cold_off
    print("cold_hop2_off:", json.dumps(r_cold_off), flush=True)

    # 2. Warm + Hop-2 OFF (Neo4j cached)
    r_warm_off = await run_once(db, hop2_enabled=False)
    r_warm_off.pop("top_cps")
    results["warm_hop2_off"] = r_warm_off
    print("warm_hop2_off:", json.dumps(r_warm_off), flush=True)

    # 3. Cold + Hop-2 ON (clear BOTH tx and contract caches for all top-25 counterparties)
    cleared = clear_ronin_caches(cache, top_cps=top_cps)
    print(f"Cleared {cleared} cache keys before cold_hop2_on", flush=True)
    r_cold_on = await run_once(db, hop2_enabled=True)
    r_cold_on.pop("top_cps")
    results["cold_hop2_on"] = r_cold_on
    print("cold_hop2_on:", json.dumps(r_cold_on), flush=True)

    # 4. Warm + Hop-2 ON
    r_warm_on = await run_once(db, hop2_enabled=True)
    r_warm_on.pop("top_cps")
    results["warm_hop2_on"] = r_warm_on
    print("warm_hop2_on:", json.dumps(r_warm_on), flush=True)

    OUT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    db.close()


if __name__ == "__main__":
    asyncio.run(main())
