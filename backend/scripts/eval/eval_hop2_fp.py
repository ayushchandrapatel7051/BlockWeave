"""Evaluate hop-2 exposure false-positive rate on label=0 wallets in the training dataset.

Uses:
1. Mixing-contracts-only matching (excludes TORN Token & governance contracts)
2. Contract check (eth_getCode != '0x', cached in Redis)
3. High fan-out filter (> 500 unique counterparties in fetched txs)
"""
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

import aiohttp

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR))
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)

from src.bigdata.eth_parallel_collector import KeyRateLimiter, load_api_keys_from_env_file
from src.blockchain.cache import BlockchainCache
from src.blockchain.ethereum import EthereumAPI
from src.database.session import SessionLocal
from src.risk.hop2_scanner import Hop2ExposureScanner
from src.risk.scoring import RiskScorer

DATASET_PATH = BACKEND_DIR / "data" / "risk_training_dataset_eth_v4.json"
ETH_ENV_PATH = BACKEND_DIR / "eth.env"
OUT_PATH = Path(__file__).resolve().parent / "hop2_fp_results.json"


async def worker(
    worker_id: int,
    api_key: str,
    queue: asyncio.Queue,
    results: list,
    stats: dict,
    lock: asyncio.Lock,
    total_wallets: int,
    t0: float,
    session: aiohttp.ClientSession,
):
    db = SessionLocal()
    api = EthereumAPI(api_key=api_key, session=session)
    cache = BlockchainCache()
    # Each worker owns 1 dedicated key at ~2.2 rps (stays cleanly under 3 rps/key)
    scanner = Hop2ExposureScanner(
        db,
        api=api,
        cache=cache,
        tx_limit=550,
        max_fanout=500,
        min_delay_seconds=0.44,
    )
    scorer = RiskScorer(db)
    hop1_limiter = KeyRateLimiter(initial_rps=2.2, min_rps=0.5, max_rps=2.4)

    try:
        while True:
            try:
                idx, sample = queue.get_nowait()
            except asyncio.QueueEmpty:
                break

            addr = sample["wallet_address"]
            addr_l = addr.lower()

            txs = None
            hop1_calls = 0
            for attempt in range(3):
                await hop1_limiter.acquire()
                try:
                    txs = await api.get_transactions(addr, limit=200)
                    hop1_calls += 1
                    hop1_limiter.on_success()
                    break
                except Exception as exc:
                    if attempt == 2:
                        async with lock:
                            stats["errors"] += 1
                            stats["done"] += 1
                            print(f"  [W{worker_id} {idx}/{total_wallets}] ERROR fetching {addr}: {exc}", flush=True)
                    else:
                        hop1_limiter.on_rate_limit()
                        await asyncio.sleep(1.0 * (attempt + 1))

            if txs is None:
                queue.task_done()
                continue

            hop1_addrs = set()
            for tx in txs:
                frm = (tx.from_address or "").lower()
                to = (tx.to_address or "").lower()
                if frm and frm != addr_l:
                    hop1_addrs.add(frm)
                if to and to != addr_l:
                    hop1_addrs.add(to)
            connected_addresses = sorted(hop1_addrs)
            hop_map = {addr_l: 0}
            for a in connected_addresses:
                hop_map[a] = 1

            hop2_res = await scanner.scan_wallet_hop2_exposure(
                wallet_address=addr,
                chain="ethereum",
                transactions=txs,
                hop1_exclude=connected_addresses,
            )

            before = scorer.calculate_risk_score(
                wallet_address=addr,
                chain="ethereum",
                transactions=txs,
                connected_addresses=connected_addresses,
                hop_map=hop_map,
                hop2_exposure=None,
            )
            after = scorer.calculate_risk_score(
                wallet_address=addr,
                chain="ethereum",
                transactions=txs,
                connected_addresses=connected_addresses,
                hop_map=hop_map,
                hop2_exposure=hop2_res,
            )

            after_types = {f.get("type") for f in after.get("risk_factors", [])}
            has_mixer_2hop = "mixer_exposure_2hop" in after_types
            has_sanc_2hop = "sanctioned_exposure_2hop" in after_types

            rec = {
                "wallet_address": addr,
                "label_source": sample.get("label_source"),
                "tx_count": len(txs),
                "cps_considered": hop2_res.get("counterparties_considered", 0),
                "cps_scanned": hop2_res.get("counterparties_scanned", 0),
                "skipped_contracts": hop2_res.get("skipped_contracts", 0),
                "skipped_high_fanout": hop2_res.get("skipped_high_fanout", 0),
                "hop2_api_calls": hop2_res.get("api_calls", 0),
                "hop2_cache_hits": hop2_res.get("cache_hits", 0),
                "score_before": before["risk_score"],
                "score_after": after["risk_score"],
                "level_before": before["risk_level"],
                "level_after": after["risk_level"],
                "has_mixer_2hop": has_mixer_2hop,
                "has_sanctioned_2hop": has_sanc_2hop,
                "hop2_mixers": hop2_res.get("hop2_mixers", []),
                "hop2_sanctioned": hop2_res.get("hop2_sanctioned", []),
                "hop2_factors": [
                    f for f in after.get("risk_factors", [])
                    if f.get("type") in ("mixer_exposure_2hop", "sanctioned_exposure_2hop")
                ],
            }

            async with lock:
                results.append(rec)
                stats["done"] += 1
                stats["hop1_api_calls"] += hop1_calls
                stats["hop2_api_calls"] += int(hop2_res.get("api_calls", 0))
                stats["hop2_cache_hits"] += int(hop2_res.get("cache_hits", 0))
                stats["total_cps_scanned"] += int(hop2_res.get("counterparties_scanned", 0))
                stats["total_skipped_contracts"] += int(hop2_res.get("skipped_contracts", 0))
                stats["total_skipped_high_fanout"] += int(hop2_res.get("skipped_high_fanout", 0))
                if has_mixer_2hop:
                    stats["mixer_hits"] += 1
                if has_sanc_2hop:
                    stats["sanctioned_hits"] += 1
                if has_mixer_2hop or has_sanc_2hop:
                    stats["any_hits"] += 1
                    print(
                        f"  HIT [{stats['done']}/{total_wallets}] {addr} ({sample.get('label_source')}): "
                        f"{before['risk_score']} -> {after['risk_score']} "
                        f"(mixer={has_mixer_2hop}, sanc={has_sanc_2hop})",
                        flush=True,
                    )
                if stats["done"] % 20 == 0 or stats["done"] == total_wallets:
                    dt = time.monotonic() - t0
                    print(
                        f"Progress {stats['done']}/{total_wallets} ({dt:.1f}s) | "
                        f"hits={stats['any_hits']} (mixer={stats['mixer_hits']}, sanc={stats['sanctioned_hits']}) | "
                        f"skip_contracts={stats['total_skipped_contracts']}, skip_fanout={stats['total_skipped_high_fanout']} | "
                        f"api={stats['hop1_api_calls'] + stats['hop2_api_calls']}, errors={stats['errors']}",
                        flush=True,
                    )

            queue.task_done()
    finally:
        db.close()


async def main():
    t0 = time.monotonic()
    raw = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    samples = raw.get("samples", raw) if isinstance(raw, dict) else raw
    neg_samples = [s for s in samples if s.get("label") == 0]
    keys = load_api_keys_from_env_file(ETH_ENV_PATH)
    print(f"Loaded {len(neg_samples)} label=0 wallets and {len(keys)} Etherscan API keys", flush=True)

    queue: asyncio.Queue = asyncio.Queue()
    for idx, sample in enumerate(neg_samples, 1):
        queue.put_nowait((idx, sample))

    results = []
    stats = {
        "done": 0,
        "errors": 0,
        "hop1_api_calls": 0,
        "hop2_api_calls": 0,
        "hop2_cache_hits": 0,
        "total_cps_scanned": 0,
        "total_skipped_contracts": 0,
        "total_skipped_high_fanout": 0,
        "mixer_hits": 0,
        "sanctioned_hits": 0,
        "any_hits": 0,
    }
    lock = asyncio.Lock()

    connector = aiohttp.TCPConnector(limit=32, ttl_dns_cache=300)
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [
            asyncio.create_task(
                worker(i + 1, key, queue, results, stats, lock, len(neg_samples), t0, session)
            )
            for i, key in enumerate(keys)
        ]
        await asyncio.gather(*tasks)

    hits = [r for r in results if r["has_mixer_2hop"] or r["has_sanctioned_2hop"]]
    summary = {
        "total_wallets": len(neg_samples),
        "evaluated": len(results),
        "errors": stats["errors"],
        "mixer_exposure_2hop_count": stats["mixer_hits"],
        "sanctioned_exposure_2hop_count": stats["sanctioned_hits"],
        "any_hop2_hit_count": stats["any_hits"],
        "hop1_api_calls": stats["hop1_api_calls"],
        "hop2_api_calls": stats["hop2_api_calls"],
        "total_api_calls": stats["hop1_api_calls"] + stats["hop2_api_calls"],
        "hop2_cache_hits": stats["hop2_cache_hits"],
        "total_cps_scanned": stats["total_cps_scanned"],
        "total_skipped_contracts": stats["total_skipped_contracts"],
        "total_skipped_high_fanout": stats["total_skipped_high_fanout"],
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "hits": hits,
    }
    OUT_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps({k: v for k, v in summary.items() if k != "hits"}, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
