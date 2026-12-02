#!/usr/bin/env python3
"""
Idempotent UTC timestamp migration & inventory script for BlockWeave.

Re-derives pre-fix (host-local / IST +05:30) persisted timestamps to canonical UTC
from raw Unix timestamps, Etherscan txlists, and Ethereum block headers wherever
available. Falls back to a fixed -05:30 shift ONLY when no raw on-chain source
exists, marking such records with ``timestamp_source: "shifted_from_ist"``.

Stores covered:
  1. PostgreSQL: analyses (first_seen, last_active, graph_data.edges, risk_assessment),
     cases, bigdata_jobs, vasp_clusters, sanctioned_addresses, users
  2. Neo4j: (:Wallet|:Contract)-[t:TRANSFERRED]->() edge timestamps & Wallet.ml_evaluated_at
  3. Redis: flushes cached keys holding timestamped / pre-fix blockchain & hop-2 results
  4. Disk reports (PDF/JSON): inventories reports predating the UTC fix for regeneration
     (never deletes files)

Usage:
  cd backend && PYTHONPATH=. ./venv/bin/python scripts/migrate_timestamps_to_utc.py           # --dry-run (default)
  cd backend && PYTHONPATH=. ./venv/bin/python scripts/migrate_timestamps_to_utc.py --apply   # apply migration
"""
from __future__ import annotations

import argparse
import glob
import json
import logging
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import redis
import requests
from sqlalchemy.orm.attributes import flag_modified

# Ensure backend/ is importable when run from repo root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.database.session import SessionLocal, engine
from src.graph.store import get_graph_store
from src.models import Analysis, BigDataJob, Case, SanctionedAddress, User, VASPCluster
from src.utils.config import settings
from src.utils.time_utils import ensure_utc, format_utc_display, format_utc_iso, utc_from_timestamp

# Quiet SQLAlchemy echo during CLI output
engine.echo = False
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

ETHERSCAN_V2_URL = "https://api.etherscan.io/v2/api"
PUBLIC_RPC_URL = "https://ethereum-rpc.publicnode.com"
PUBLIC_RPC_MIN_BLOCK = 15_500_000
IST_OFFSET = timedelta(hours=5, minutes=30)

# Redis prefixes that cache timestamped blockchain data or pre-fix hop-2 scans
REDIS_FLUSH_PREFIXES = (
    "blockchain:transactions:*",
    "blockchain:wallet_info:*",
    "blockchain:risk_hop2_cp_v1:*",
    "blockchain:risk_hop2_cp_v2:*",
)

# Regex for naive ISO-8601 timestamps without timezone suffix
NAIVE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?$")


def _load_etherscan_keys() -> List[str]:
    """Load configured Etherscan API keys from backend/eth.env + settings (without logging)."""
    keys: List[str] = []
    eth_env = BACKEND_DIR / "eth.env"
    if eth_env.exists():
        for raw_line in eth_env.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k.startswith("ETHERSCAN_API_KEY") and v and v not in keys:
                keys.append(v)
    if settings.ETHERSCAN_API_KEY and settings.ETHERSCAN_API_KEY not in keys:
        keys.append(settings.ETHERSCAN_API_KEY)
    return keys


def _parse_naive_or_aware_iso(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a datetime (naive if no tzinfo)."""
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _is_explicit_utc_iso(value: Any) -> bool:
    return isinstance(value, str) and value.strip().endswith("Z")


class BlockTimestampResolver:
    """Resolves canonical Ethereum UTC Unix timestamps from txlists, RPC, and Etherscan."""

    def __init__(self) -> None:
        self.api_keys = _load_etherscan_keys()
        self.tx_to_unix: Dict[str, int] = {}
        self.block_to_unix: Dict[int, int] = {}
        self.wallet_bounds: Dict[str, Tuple[int, int]] = {}  # addr_lower -> (min_unix, max_unix)
        self._key_idx = 0

    def _next_key(self) -> Optional[str]:
        if not self.api_keys:
            return None
        key = self.api_keys[self._key_idx % len(self.api_keys)]
        self._key_idx += 1
        return key

    def prefetch_wallet_txlists(self, addresses: Iterable[str]) -> None:
        """Fetch raw Etherscan txlists for root wallets to resolve tx hashes and wallet bounds."""
        unique = sorted({a.lower() for a in addresses if a and a.startswith("0x")})
        if not unique or not self.api_keys:
            return

        session = requests.Session()
        for addr in unique:
            min_unix: Optional[int] = None
            max_unix: Optional[int] = None
            # Exact first_seen (sort=asc, offset=1) and last_active (sort=desc, offset=1)
            # so wallets with >10,000 txs are never truncated by the page limit.
            for sort_dir in ("asc", "desc"):
                key = self._next_key()
                try:
                    resp = session.get(
                        ETHERSCAN_V2_URL,
                        params={
                            "chainid": 1,
                            "module": "account",
                            "action": "txlist",
                            "address": addr,
                            "startblock": 0,
                            "endblock": 99_999_999,
                            "page": 1,
                            "offset": 1,
                            "sort": sort_dir,
                            "apikey": key,
                        },
                        timeout=15,
                    )
                    rows = resp.json().get("result")
                    if isinstance(rows, list) and rows and rows[0].get("timeStamp"):
                        ts_val = int(rows[0]["timeStamp"])
                        if sort_dir == "asc":
                            min_unix = ts_val
                        else:
                            max_unix = ts_val
                except Exception:
                    pass
                time.sleep(0.22)

            for action in ("txlist", "txlistinternal"):
                key = self._next_key()
                try:
                    resp = session.get(
                        ETHERSCAN_V2_URL,
                        params={
                            "chainid": 1,
                            "module": "account",
                            "action": action,
                            "address": addr,
                            "startblock": 0,
                            "endblock": 99_999_999,
                            "page": 1,
                            "offset": 10_000,
                            "sort": "desc",
                            "apikey": key,
                        },
                        timeout=20,
                    )
                    payload = resp.json()
                    rows = payload.get("result")
                    if not isinstance(rows, list):
                        continue
                    for tx in rows:
                        ts_raw = tx.get("timeStamp")
                        if ts_raw is None:
                            continue
                        ts_int = int(ts_raw)
                        txh = (tx.get("hash") or "").lower()
                        if txh:
                            self.tx_to_unix[txh] = ts_int
                        blk_raw = tx.get("blockNumber")
                        if blk_raw is not None:
                            try:
                                self.block_to_unix[int(blk_raw)] = ts_int
                            except (TypeError, ValueError):
                                pass
                except Exception:
                    continue
                time.sleep(0.22)
            if min_unix is not None and max_unix is not None:
                self.wallet_bounds[addr] = (min_unix, max_unix)

    def resolve_blocks(self, block_numbers: Iterable[int]) -> None:
        """Resolve any missing Ethereum block numbers via batched JSON-RPC + Etherscan fallback."""
        missing = sorted({int(b) for b in block_numbers if int(b) not in self.block_to_unix})
        if not missing:
            return

        recent = [b for b in missing if b >= PUBLIC_RPC_MIN_BLOCK]
        older = [b for b in missing if b < PUBLIC_RPC_MIN_BLOCK]

        # 1) Batched JSON-RPC for post-pruning blocks (>= 15,500,000)
        if recent:
            batch_size = 50
            batches = [recent[i : i + batch_size] for i in range(0, len(recent), batch_size)]

            def _fetch_rpc_batch(blks: List[int]) -> Dict[int, int]:
                req_body = [
                    {
                        "jsonrpc": "2.0",
                        "id": b,
                        "method": "eth_getBlockByNumber",
                        "params": [hex(b), False],
                    }
                    for b in blks
                ]
                for attempt in range(3):
                    try:
                        r = requests.post(PUBLIC_RPC_URL, json=req_body, timeout=20)
                        if r.status_code != 200:
                            time.sleep(0.5 * (attempt + 1))
                            continue
                        items = r.json()
                        if not isinstance(items, list):
                            time.sleep(0.5 * (attempt + 1))
                            continue
                        out: Dict[int, int] = {}
                        for item in items:
                            res = item.get("result")
                            if isinstance(res, dict) and res.get("timestamp"):
                                out[int(item["id"])] = int(res["timestamp"], 16)
                        return out
                    except Exception:
                        time.sleep(0.5 * (attempt + 1))
                return {}

            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(_fetch_rpc_batch, batch) for batch in batches]
                done_batches = 0
                for fut in as_completed(futures):
                    self.block_to_unix.update(fut.result())
                    done_batches += 1
                    if len(batches) > 10 and done_batches % 25 == 0:
                        print(
                            f"  ...RPC block batches: {done_batches}/{len(batches)} "
                            f"({len(self.block_to_unix)} blocks resolved)",
                            flush=True,
                        )

        # Collect anything still unresolved (older blocks + any RPC misses)
        still_missing = sorted(set(older) | {b for b in recent if b not in self.block_to_unix})
        if not still_missing or not self.api_keys:
            return

        # 2) Multi-key Etherscan block/getblockreward fallback for pre-15.5M blocks
        n_keys = len(self.api_keys)
        buckets: List[List[int]] = [[] for _ in range(n_keys)]
        for idx, blk in enumerate(still_missing):
            buckets[idx % n_keys].append(blk)

        def _fetch_etherscan_bucket(api_key: str, blks: List[int]) -> Dict[int, int]:
            sess = requests.Session()
            out: Dict[int, int] = {}
            for blk in blks:
                for attempt in range(3):
                    try:
                        resp = sess.get(
                            ETHERSCAN_V2_URL,
                            params={
                                "chainid": 1,
                                "module": "block",
                                "action": "getblockreward",
                                "blockno": blk,
                                "apikey": api_key,
                            },
                            timeout=12,
                        )
                        data = resp.json()
                        res = data.get("result")
                        if isinstance(res, dict) and res.get("timeStamp"):
                            out[blk] = int(res["timeStamp"])
                            break
                        # Rate-limit backoff
                        if "rate limit" in str(res).lower() or data.get("status") == "0":
                            time.sleep(0.35 * (attempt + 1))
                            continue
                    except Exception:
                        time.sleep(0.3 * (attempt + 1))
                time.sleep(0.24)
            return out

        with ThreadPoolExecutor(max_workers=min(n_keys, 7)) as pool:
            futs = [
                pool.submit(_fetch_etherscan_bucket, self.api_keys[i], buckets[i])
                for i in range(n_keys)
                if buckets[i]
            ]
            for fut in as_completed(futs):
                self.block_to_unix.update(fut.result())


def _resolve_edge_utc(
    edge: Dict[str, Any],
    resolver: BlockTimestampResolver,
    already_utc_row: bool = False,
    dry_run_unfetched_blocks: bool = False,
) -> Tuple[Optional[datetime], str]:
    """Return (naive_utc_datetime, timestamp_source) for a graph edge."""
    # 1) Raw unix timestamp directly stored on edge
    for raw_key in ("unix_timestamp", "timeStamp", "raw_timestamp"):
        if edge.get(raw_key) is not None:
            try:
                return utc_from_timestamp(int(edge[raw_key])), "re_derived_from_raw_unix"
            except (TypeError, ValueError):
                pass

    # 2) Canonical tx_hash lookup
    txh = (edge.get("tx_hash") or "").lower()
    if txh and txh in resolver.tx_to_unix:
        return utc_from_timestamp(resolver.tx_to_unix[txh]), "re_derived_from_tx"

    # 3) Canonical block_number lookup
    blk = edge.get("block_number")
    if blk is not None:
        try:
            blk_int = int(blk)
            if blk_int in resolver.block_to_unix:
                return utc_from_timestamp(resolver.block_to_unix[blk_int]), "re_derived_from_block"
        except (TypeError, ValueError):
            pass

    # 4) Already explicitly UTC-tagged (e.g. ends in Z)
    stored = edge.get("timestamp")
    parsed = _parse_naive_or_aware_iso(stored)
    if parsed is None:
        return None, "missing"
    if _is_explicit_utc_iso(stored) or parsed.tzinfo is not None or already_utc_row:
        return ensure_utc(parsed), "already_utc"

    # In fast --dry-run, edges with a block_number not in the sampled set will be
    # re-derived from their block header on --apply (not shifted blindly).
    if dry_run_unfetched_blocks and blk is not None:
        return ensure_utc(parsed - IST_OFFSET), "will_re_derive_from_block"

    # 5) Last-resort fallback: fixed IST (-05:30) shift, explicitly flagged
    return ensure_utc(parsed - IST_OFFSET), "shifted_from_ist"


def _analysis_needs_migration(analysis: Analysis) -> bool:
    """Return True if an Analysis row still has unmigrated or non-UTC-normalized timestamps."""
    gd = analysis.graph_data if isinstance(analysis.graph_data, dict) else None
    ra = analysis.risk_assessment if isinstance(analysis.risk_assessment, dict) else None

    if gd and gd.get("timestamp_migrated_utc") is True:
        # Also verify risk_assessment.timestamp has explicit Z if present
        if ra and isinstance(ra.get("timestamp"), str) and not _is_explicit_utc_iso(ra["timestamp"]):
            return True
        return False

    edges = (gd or {}).get("edges") or []
    if edges:
        return True
    if analysis.first_seen is not None or analysis.last_active is not None:
        return True
    if ra and isinstance(ra.get("timestamp"), str) and not _is_explicit_utc_iso(ra["timestamp"]):
        return True
    return False


def _scan_disk_reports() -> Tuple[List[Dict[str, Any]], float]:
    """List generated PDF/JSON reports on disk that predate the UTC fix (never deletes)."""
    time_utils_path = BACKEND_DIR / "src" / "utils" / "time_utils.py"
    fix_cutoff_ts = time_utils_path.stat().st_mtime if time_utils_path.exists() else time.time()

    search_roots = [
        BACKEND_DIR / "docs",
        BACKEND_DIR / "reports",
        REPO_ROOT / "reports",
    ]
    candidates: List[Path] = []
    for root in search_roots:
        if root.exists():
            for ext in ("*.pdf", "*.json"):
                candidates.extend(root.rglob(ext))

    flagged: List[Dict[str, Any]] = []
    for path in sorted(set(candidates)):
        stat = path.stat()
        mtime = stat.st_mtime
        reasons: List[str] = []
        if mtime < fix_cutoff_ts:
            reasons.append("predates_utc_fix")
        if path.suffix.lower() == ".json":
            try:
                content = json.loads(path.read_text(encoding="utf-8"))
                naive_keys = _find_naive_iso_keys(content)
                if naive_keys:
                    reasons.append(f"naive_iso_fields({','.join(naive_keys[:4])})")
            except Exception:
                pass
        if reasons:
            flagged.append(
                {
                    "path": str(path.relative_to(REPO_ROOT)),
                    "mtime_utc": format_utc_iso(utc_from_timestamp(mtime)),
                    "reasons": reasons,
                }
            )
    return flagged, fix_cutoff_ts


def _find_naive_iso_keys(obj: Any, prefix: str = "", limit: int = 8) -> List[str]:
    found: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, str) and NAIVE_ISO_RE.match(v.strip()):
                found.append(full)
            elif isinstance(v, (dict, list)) and len(found) < limit:
                found.extend(_find_naive_iso_keys(v, full, limit - len(found)))
            if len(found) >= limit:
                break
    elif isinstance(obj, list):
        for idx, item in enumerate(obj[:5]):
            if isinstance(item, (dict, list)) and len(found) < limit:
                found.extend(_find_naive_iso_keys(item, f"{prefix}[{idx}]", limit - len(found)))
    return found


def run_migration(apply: bool = False) -> Dict[str, Any]:
    """Run full inventory + dry-run or apply migration across Postgres, Neo4j, Redis, disk."""
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"=== BlockWeave UTC Timestamp Migration ({mode}) ===\n")

    db = SessionLocal()
    sample_pool: List[Dict[str, str]] = []
    samples: List[Dict[str, str]] = []
    stats: Dict[str, Any] = {
        "mode": mode,
        "postgres": {},
        "neo4j": {},
        "redis": {},
        "disk_reports": [],
    }

    try:
        # ------------------------------------------------------------------
        # 1. PostgreSQL Inventory
        # ------------------------------------------------------------------
        all_analyses = db.query(Analysis).order_by(Analysis.created_at.asc()).all()
        to_migrate = [a for a in all_analyses if _analysis_needs_migration(a)]

        cases_count = db.query(Case).count()
        bigdata_count = db.query(BigDataJob).count()
        vasp_count = db.query(VASPCluster).count()
        sanctioned_count = db.query(SanctionedAddress).count()
        users_count = db.query(User).count()

        # Check bigdata_jobs.result JSON for naive timestamps
        bigdata_naive_rows = 0
        for job in db.query(BigDataJob).all():
            if isinstance(job.result, dict) and _find_naive_iso_keys(job.result):
                bigdata_naive_rows += 1

        # Collect wallets & blocks needed for canonical re-derivation
        resolver = BlockTimestampResolver()
        eth_wallets: Set[str] = set()
        eth_blocks: Set[int] = set()
        sample_blocks: Set[int] = set()
        for a in to_migrate:
            if (a.chain or "").lower() == "ethereum":
                eth_wallets.add(a.wallet_address.lower())
                edges = (a.graph_data or {}).get("edges") or []
                for idx, e in enumerate(edges):
                    if e.get("block_number") is not None:
                        try:
                            b_int = int(e["block_number"])
                            eth_blocks.add(b_int)
                            if idx == 0 or idx == len(edges) - 1:
                                sample_blocks.add(b_int)
                        except (TypeError, ValueError):
                            pass

        t0 = time.time()
        if eth_wallets:
            blocks_to_fetch = eth_blocks if apply else sample_blocks
            print(
                f"Resolving canonical UTC timestamps for {len(eth_wallets)} Ethereum wallet(s) "
                f"and {len(blocks_to_fetch)} {'unique' if apply else 'sampled'} block(s) "
                f"(out of {len(eth_blocks)} total unique blocks)...",
                flush=True,
            )
            resolver.prefetch_wallet_txlists(eth_wallets)
            resolver.resolve_blocks(blocks_to_fetch)
            print(
                f"Resolved {len(resolver.tx_to_unix)} tx timestamps and "
                f"{len(resolver.block_to_unix)} block timestamps in {time.time() - t0:.1f}s.\n",
                flush=True,
            )

        analyses_updated = 0
        edges_total = 0
        edges_re_derived = 0
        edges_already_utc = 0
        edges_shifted_fallback = 0
        first_seen_updated = 0
        last_active_updated = 0
        risk_ts_normalized = 0

        for a in to_migrate:
            row_changed = False
            addr_lower = (a.wallet_address or "").lower()
            gd = dict(a.graph_data) if isinstance(a.graph_data, dict) else None
            ra = dict(a.risk_assessment) if isinstance(a.risk_assessment, dict) else None

            row_edges_re_derived = 0
            row_edges_shifted = 0
            row_edges_already_utc = 0
            root_edge_dts: List[datetime] = []

            if gd is not None and isinstance(gd.get("edges"), list):
                new_edges = []
                all_edges_already_z = all(
                    _is_explicit_utc_iso(e.get("timestamp"))
                    for e in gd["edges"]
                    if e.get("timestamp") is not None
                )
                for idx, edge in enumerate(gd["edges"]):
                    edges_total += 1
                    e_copy = dict(edge)
                    before_ts = e_copy.get("timestamp")
                    dt_utc, src = _resolve_edge_utc(
                        e_copy,
                        resolver,
                        already_utc_row=all_edges_already_z,
                        dry_run_unfetched_blocks=not apply,
                    )
                    if dt_utc is not None:
                        after_iso = format_utc_iso(dt_utc)
                        after_disp = format_utc_display(dt_utc)
                        if _is_explicit_utc_iso(before_ts) and before_ts == after_iso:
                            edges_already_utc += 1
                            row_edges_already_utc += 1
                        elif src in (
                            "re_derived_from_raw_unix",
                            "re_derived_from_tx",
                            "re_derived_from_block",
                            "will_re_derive_from_block",
                        ):
                            edges_re_derived += 1
                            row_edges_re_derived += 1
                        elif src == "shifted_from_ist":
                            edges_shifted_fallback += 1
                            row_edges_shifted += 1
                            e_copy["timestamp_source"] = "shifted_from_ist"
                        else:
                            edges_already_utc += 1
                            row_edges_already_utc += 1

                        if (
                            (e_copy.get("source") or "").lower() == addr_lower
                            or (e_copy.get("target") or "").lower() == addr_lower
                        ):
                            root_edge_dts.append(dt_utc)

                        if before_ts != after_iso or e_copy.get("timestamp_utc") != after_disp:
                            if idx == 0 and before_ts != after_iso:
                                sample_pool.append(
                                    {
                                        "kind": "edge",
                                        "store": "postgres.analyses.graph_data.edges[0]",
                                        "record": f"{str(a.id)[:8]} (blk={e_copy.get('block_number')})",
                                        "before": str(before_ts),
                                        "after": str(after_iso),
                                        "source": src,
                                    }
                                )
                            e_copy["timestamp"] = after_iso
                            e_copy["timestamp_utc"] = after_disp
                            row_changed = True
                    new_edges.append(e_copy)
                gd["edges"] = new_edges

            # Re-derive first_seen and last_active
            fs_source = None
            la_source = None
            bounds = resolver.wallet_bounds.get(addr_lower)
            if a.first_seen is not None:
                before_fs = ensure_utc(a.first_seen)
                if bounds:
                    after_fs = utc_from_timestamp(bounds[0])
                    fs_source = "re_derived_from_tx"
                elif root_edge_dts:
                    after_fs = min(root_edge_dts)
                    fs_source = "re_derived_from_block"
                else:
                    after_fs = before_fs - IST_OFFSET
                    fs_source = "shifted_from_ist"
                if before_fs != after_fs:
                    first_seen_updated += 1
                    row_changed = True
                    sample_pool.append(
                        {
                            "kind": "first_seen",
                            "store": "postgres.analyses.first_seen",
                            "record": f"{str(a.id)[:8]} ({a.wallet_address[:12]}..)",
                            "before": before_fs.replace(tzinfo=None).isoformat(),
                            "after": format_utc_iso(after_fs) or "",
                            "source": fs_source,
                        }
                    )
                    if apply:
                        a.first_seen = after_fs

            if a.last_active is not None:
                before_la = ensure_utc(a.last_active)
                if bounds:
                    after_la = utc_from_timestamp(bounds[1])
                    la_source = "re_derived_from_tx"
                elif root_edge_dts:
                    after_la = max(root_edge_dts)
                    la_source = "re_derived_from_block"
                else:
                    after_la = before_la - IST_OFFSET
                    la_source = "shifted_from_ist"
                if before_la != after_la:
                    last_active_updated += 1
                    row_changed = True
                    sample_pool.append(
                        {
                            "kind": "last_active",
                            "store": "postgres.analyses.last_active",
                            "record": f"{str(a.id)[:8]} ({a.wallet_address[:12]}..)",
                            "before": before_la.replace(tzinfo=None).isoformat(),
                            "after": format_utc_iso(after_la) or "",
                            "source": la_source,
                        }
                    )
                    if apply:
                        a.last_active = after_la

            # Normalize risk_assessment.timestamp (already UTC from utcnow(), just add Z + display)
            if ra is not None and isinstance(ra.get("timestamp"), str):
                before_ra = ra["timestamp"]
                if not _is_explicit_utc_iso(before_ra):
                    parsed_ra = _parse_naive_or_aware_iso(before_ra)
                    if parsed_ra is not None:
                        after_ra = format_utc_iso(parsed_ra)
                        ra["timestamp"] = after_ra
                        ra["timestamp_utc"] = format_utc_display(parsed_ra)
                        risk_ts_normalized += 1
                        row_changed = True
                        sample_pool.append(
                            {
                                "kind": "risk_ts",
                                "store": "postgres.analyses.risk_assessment.timestamp",
                                "record": str(a.id)[:8],
                                "before": before_ra,
                                "after": str(after_ra),
                                "source": "utc_normalized",
                            }
                        )
                        if apply:
                            a.risk_assessment = ra
                            flag_modified(a, "risk_assessment")

            # Stamp idempotency marker on graph_data
            if gd is not None and gd.get("timestamp_migrated_utc") is not True:
                if row_edges_shifted > 0 or fs_source == "shifted_from_ist" or la_source == "shifted_from_ist":
                    primary_source = "shifted_from_ist"
                elif row_edges_re_derived > 0:
                    primary_source = "re_derived_from_block_and_tx"
                elif fs_source in ("re_derived_from_tx", "re_derived_from_block"):
                    primary_source = fs_source
                else:
                    primary_source = "already_utc"
                gd["timestamp_migrated_utc"] = True
                gd["timestamp_source"] = primary_source
                gd["timestamp_migration"] = {
                    "migrated_at": format_utc_iso(datetime.now(timezone.utc)),
                    "edges_re_derived": row_edges_re_derived,
                    "edges_already_utc": row_edges_already_utc,
                    "edges_shifted_fallback": row_edges_shifted,
                    "first_seen_source": fs_source,
                    "last_active_source": la_source,
                }
                row_changed = True
                if apply:
                    a.graph_data = gd
                    flag_modified(a, "graph_data")

            if row_changed:
                analyses_updated += 1

        if apply and analyses_updated > 0:
            db.commit()

        stats["postgres"] = {
            "analyses_total": len(all_analyses),
            "analyses_pending_migration": len(to_migrate),
            "analyses_to_update": analyses_updated,
            "edges_inspected": edges_total,
            "edges_re_derived_from_chain": edges_re_derived,
            "edges_already_utc": edges_already_utc,
            "edges_shifted_from_ist_fallback": edges_shifted_fallback,
            "first_seen_updated": first_seen_updated,
            "last_active_updated": last_active_updated,
            "risk_assessment_ts_normalized": risk_ts_normalized,
            "cases_total": cases_count,
            "bigdata_jobs_total": bigdata_count,
            "bigdata_jobs_with_naive_json_ts": bigdata_naive_rows,
            "vasp_clusters_total": vasp_count,
            "sanctioned_addresses_total": sanctioned_count,
            "users_total": users_count,
        }

        # ------------------------------------------------------------------
        # 2. Neo4j Inventory & Migration
        # ------------------------------------------------------------------
        gs = get_graph_store()
        if gs.is_available():
            try:
                with gs._session() as session:
                    edge_rows = session.run(
                        """
                        MATCH ()-[t:TRANSFERRED]->()
                        WHERE coalesce(t.timestamp_migrated_utc, false) = false
                          AND t.timestamp IS NOT NULL
                        RETURN t.edge_id AS edge_id,
                               t.tx_hash AS tx_hash,
                               t.block_number AS block_number,
                               t.timestamp AS timestamp
                        """
                    ).data()
                    node_cnt = session.run(
                        "MATCH (n:Wallet) WHERE n.ml_evaluated_at IS NOT NULL RETURN count(n) AS c"
                    ).single()["c"]

                    neo4j_blocks = {
                        int(r["block_number"])
                        for r in edge_rows
                        if r.get("block_number") is not None
                    }
                    if neo4j_blocks:
                        resolver.resolve_blocks(neo4j_blocks)

                    neo_re_derived = 0
                    neo_shifted = 0
                    for rec in edge_rows:
                        dt_utc, src = _resolve_edge_utc(rec, resolver)
                        if dt_utc is None:
                            continue
                        after_iso = format_utc_iso(dt_utc)
                        if src == "shifted_from_ist":
                            neo_shifted += 1
                        else:
                            neo_re_derived += 1
                        if str(rec.get("timestamp")) != str(after_iso):
                            sample_pool.append(
                                {
                                    "kind": "neo4j_edge",
                                    "store": "neo4j.TRANSFERRED.timestamp",
                                    "record": str(rec.get("edge_id"))[:24],
                                    "before": str(rec.get("timestamp")),
                                    "after": str(after_iso),
                                    "source": src,
                                }
                            )
                        if apply:
                            session.run(
                                """
                                MATCH ()-[t:TRANSFERRED {edge_id: $edge_id}]->()
                                SET t.timestamp = $ts,
                                    t.timestamp_utc = $ts_utc,
                                    t.timestamp_migrated_utc = true,
                                    t.timestamp_source = $src
                                """,
                                edge_id=rec["edge_id"],
                                ts=after_iso,
                                ts_utc=format_utc_display(dt_utc),
                                src=src,
                            )

                stats["neo4j"] = {
                    "available": True,
                    "edges_pending_migration": len(edge_rows),
                    "edges_re_derived_from_chain": neo_re_derived,
                    "edges_shifted_from_ist_fallback": neo_shifted,
                    "wallet_nodes_with_ml_evaluated_at": node_cnt,
                }
            except Exception as exc:
                stats["neo4j"] = {"available": False, "error": str(exc)}
        else:
            stats["neo4j"] = {
                "available": False,
                "note": "Neo4j is offline (bolt://localhost:7687 unreachable); skipped.",
            }

        # ------------------------------------------------------------------
        # 3. Redis Cache Inventory & Flush
        # ------------------------------------------------------------------
        try:
            r = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_connect_timeout=2)
            r.ping()
            prefix_counts: Dict[str, int] = {}
            keys_to_flush: List[str] = []
            for pattern in REDIS_FLUSH_PREFIXES:
                matched = r.keys(pattern)
                prefix_counts[pattern] = len(matched)
                keys_to_flush.extend(matched)
            contract_keys = len(r.keys("blockchain:risk_hop2_is_contract_v1:*"))
            flushed = 0
            if apply and keys_to_flush:
                # Delete in chunks to stay friendly to Redis
                for i in range(0, len(keys_to_flush), 500):
                    flushed += int(r.delete(*keys_to_flush[i : i + 500]))
            stats["redis"] = {
                "available": True,
                "matched_by_prefix": prefix_counts,
                "keys_to_flush": len(keys_to_flush),
                "keys_flushed": flushed,
                "preserved_non_timestamp_keys": {
                    "blockchain:risk_hop2_is_contract_v1:*": contract_keys
                },
            }
        except Exception as exc:
            stats["redis"] = {"available": False, "error": str(exc)}

        # ------------------------------------------------------------------
        # 4. Generated Disk Reports Inventory (list only — never delete)
        # ------------------------------------------------------------------
        flagged_reports, cutoff_ts = _scan_disk_reports()
        stats["disk_reports"] = flagged_reports

        # ------------------------------------------------------------------
        # Print Human-Readable Summary
        # ------------------------------------------------------------------
        pg = stats["postgres"]
        print("[1] PostgreSQL")
        print(f"    analyses:             {pg['analyses_total']} total | {pg['analyses_pending_migration']} pending migration | {pg['analyses_to_update']} {'updated' if apply else 'to update'}")
        print(f"      - graph edges:      {pg['edges_inspected']} inspected ({pg['edges_re_derived_from_chain']} re-derived from chain, {pg['edges_already_utc']} already UTC, {pg['edges_shifted_from_ist_fallback']} shifted_from_ist fallback)")
        print(f"      - first_seen:       {pg['first_seen_updated']} {'updated' if apply else 'to update'}")
        print(f"      - last_active:      {pg['last_active_updated']} {'updated' if apply else 'to update'}")
        print(f"      - risk_assessment:  {pg['risk_assessment_ts_normalized']} UTC timestamps normalized with 'Z'")
        print(f"    cases:                {pg['cases_total']} total (created_at/updated_at already UTC)")
        print(f"    bigdata_jobs:         {pg['bigdata_jobs_total']} total ({pg['bigdata_jobs_with_naive_json_ts']} with naive JSON timestamps)")
        print(f"    vasp_clusters:        {pg['vasp_clusters_total']} total (last_verified/created_at already UTC)")
        print(f"    sanctioned_addresses: {pg['sanctioned_addresses_total']} total (listed_date/created_at already UTC)")
        print(f"    users:                {pg['users_total']} total")
        print()

        neo = stats["neo4j"]
        print("[2] Neo4j")
        if neo.get("available"):
            print(f"    TRANSFERRED edges:    {neo['edges_pending_migration']} pending ({neo['edges_re_derived_from_chain']} re-derived, {neo['edges_shifted_from_ist_fallback']} shifted_from_ist fallback)")
            print(f"    Wallet ML timestamps: {neo['wallet_nodes_with_ml_evaluated_at']} nodes (already UTC ISO Z)")
        else:
            print(f"    {neo.get('note') or neo.get('error')}")
        print()

        red = stats["redis"]
        print("[3] Redis Cache")
        if red.get("available"):
            for pat, cnt in red["matched_by_prefix"].items():
                print(f"    {pat:34s} {cnt} keys")
            action_word = "flushed" if apply else "to flush"
            print(f"    Total {action_word}: {red['keys_flushed'] if apply else red['keys_to_flush']} keys")
            for pat, cnt in red["preserved_non_timestamp_keys"].items():
                print(f"    Preserved (no timestamps): {pat} ({cnt} keys)")
        else:
            print(f"    Unavailable: {red.get('error')}")
        print()

        print(f"[4] Generated Reports on Disk Predating UTC Fix ({format_utc_iso(utc_from_timestamp(cutoff_ts))}) — NOT DELETED")
        if flagged_reports:
            for rep in flagged_reports:
                print(f"    - {rep['path']}  (mtime: {rep['mtime_utc']}, flags: {', '.join(rep['reasons'])})")
        else:
            print("    None found.")
        print()

        # Select up to 5 diverse before/after samples across fields & analyses
        picked_idx: Set[int] = set()
        for desired_kind in ("edge", "first_seen", "last_active", "risk_ts", "neo4j_edge"):
            for i, item in enumerate(sample_pool):
                if i not in picked_idx and item.get("kind") == desired_kind:
                    samples.append(item)
                    picked_idx.add(i)
                    break
            if len(samples) >= 5:
                break
        for i, item in enumerate(sample_pool):
            if len(samples) >= 5:
                break
            if i not in picked_idx:
                samples.append(item)
                picked_idx.add(i)

        print(f"[5] Sample Before -> After Values (showing {len(samples)} of max 5)")
        if samples:
            for idx, s in enumerate(samples, 1):
                print(f"    {idx}. [{s['store']}] {s['record']}")
                print(f"       before: {s['before']}")
                print(f"       after:  {s['after']}  (source: {s['source']})")
        else:
            print("    No timestamp changes required (all persisted records already migrated).")

        if not apply:
            print("\nDry-run complete. No data was modified. Re-run with --apply to commit changes.")
        else:
            print("\nMigration applied successfully. Re-running this script will be a no-op.")

        return stats
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inventory and migrate pre-fix persisted timestamps to canonical UTC."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Show per-store counts and 5 sample before/after values without modifying data (default).",
    )
    group.add_argument(
        "--apply",
        action="store_true",
        help="Apply the UTC timestamp migration and flush affected Redis cache keys.",
    )
    args = parser.parse_args()
    run_migration(apply=bool(args.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
