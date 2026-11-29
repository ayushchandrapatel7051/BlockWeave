"""
Parallel asynchronous Ethereum transaction collector for BlockWeave.

Fetches full Ethereum mainnet blocks via Etherscan API V2
(`module=proxy&action=eth_getBlockByNumber&boolean=true`) across multiple API
keys concurrently, normalizes transactions into BlockWeave's canonical 9-column
schema, writes Snappy-compressed Parquet chunks atomically, and maintains a
resumable checkpoint manifest so interrupted runs continue seamlessly.

Empirical Etherscan V2 Free Tier limits observed on `api.etherscan.io/v2/api`:
- 3 calls/second per API key (keys have independent per-second buckets, while
  shared IP/account burst limits are defended against via AdaptiveThrottleGate).
- `eth_getBlockByNumber(boolean=true)` returns ~150-380 transactions per call
  and includes exact effective `gasPrice`. `eth_getBlockReceipts` is unavailable
  on the free tier, so `fee` is recorded as the documented upper-bound
  `(gas_limit * effective_gasPrice) / 1e18` ETH.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Set, Tuple

import aiohttp
import pyarrow as pa
import pyarrow.parquet as pq

from src.bigdata.transaction_processor import (
    TransactionProcessor,
    validate_blockchain_address,
)
from src.utils.logger import logger

ETHERSCAN_V2_URL = "https://api.etherscan.io/v2/api"
ETH_CHAIN_ID = 1

_KEY_FORMAT_RE = re.compile(r"^[A-Za-z0-9]{20,64}$")
_APIKEY_SCRUB_RE = re.compile(r"(apikey=)[^&\s\"']+", re.IGNORECASE)

# Canonical PyArrow schema matching `get_transaction_spark_schema()` (Spark 3.5 compatible)
PA_TRANSACTION_SCHEMA = pa.schema(
    [
        pa.field("tx_hash", pa.string(), nullable=False),
        pa.field("network", pa.string(), nullable=False),
        pa.field("sender_address", pa.string(), nullable=False),
        pa.field("receiver_address", pa.string(), nullable=False),
        pa.field("amount", pa.float64(), nullable=False),
        pa.field("timestamp", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("fee", pa.float64(), nullable=False),
        pa.field("block_number", pa.int64(), nullable=False),
        pa.field("asset", pa.string(), nullable=True),
    ]
)


def mask_api_key(key: str) -> str:
    """Mask an API key for safe logging/reporting."""
    cleaned = (key or "").strip()
    if len(cleaned) <= 8:
        return "***"
    return f"{cleaned[:4]}...{cleaned[-4:]}"


def scrub_secrets(text: str) -> str:
    """Scrub any `apikey=...` query parameters from error/log strings."""
    return _APIKEY_SCRUB_RE.sub(r"\1***REDACTED***", str(text))


def load_api_keys_from_env_file(env_path: str | Path) -> List[str]:
    """Securely load and deduplicate Ethereum API keys from an env file.

    Supports both:
    - One raw API key per line (as in `backend/eth.env`)
    - Standard `KEY=VALUE` lines (e.g. `ETHERSCAN_API_KEY_1=...`)
    Skips blank lines and `#` comments. Validates key syntax without logging raw values.
    """
    path = Path(env_path)
    if not path.exists():
        raise FileNotFoundError(f"Ethereum API key file not found: {path}")

    keys: List[str] = []
    seen: Set[str] = set()
    invalid_lines = 0

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            _, value = line.split("=", 1)
            candidate = value.strip().strip('"').strip("'")
        else:
            candidate = line.strip().strip('"').strip("'")

        if not _KEY_FORMAT_RE.match(candidate):
            invalid_lines += 1
            continue
        if candidate not in seen:
            seen.add(candidate)
            keys.append(candidate)

    logger.info(
        f"Loaded {len(keys)} unique syntactically valid API keys from {path.name} "
        f"(skipped_invalid_lines={invalid_lines})"
    )
    if not keys:
        raise ValueError(f"No valid API keys found in {path}")
    return keys


def _parse_hex_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return default
    if text.startswith(("0x", "0X")):
        return int(text, 16)
    return int(text)


def normalize_etherscan_block_tx(
    raw_tx: Dict[str, Any],
    block_number: int,
    block_timestamp_utc: datetime,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Normalize one Etherscan `eth_getBlockByNumber` transaction into BlockWeave's schema.

    Returns `(record, None)` on success or `(None, skip_reason)` otherwise.
    Contract-creation transactions (`to` is None/empty) are explicitly separated
    as `contract_creation_null_to` so burn address `0x000...` is never polluted.
    """
    if not isinstance(raw_tx, dict):
        return None, "malformed_tx_object"

    tx_hash = (raw_tx.get("hash") or "").strip().lower()
    if not tx_hash or not tx_hash.startswith("0x") or len(tx_hash) != 66:
        return None, "invalid_tx_hash"

    sender = (raw_tx.get("from") or "").strip()
    receiver = raw_tx.get("to")
    if receiver is None or not str(receiver).strip():
        return None, "contract_creation_null_to"
    receiver_str = str(receiver).strip()

    if not validate_blockchain_address(sender, "ethereum"):
        return None, "invalid_sender_address"
    if not validate_blockchain_address(receiver_str, "ethereum"):
        return None, "invalid_receiver_address"

    try:
        value_wei = _parse_hex_int(raw_tx.get("value"), 0)
        gas_limit = _parse_hex_int(raw_tx.get("gas"), 0)
        gas_price_wei = _parse_hex_int(raw_tx.get("gasPrice"), 0)
        tx_block = _parse_hex_int(raw_tx.get("blockNumber"), block_number)
    except (ValueError, TypeError):
        return None, "invalid_numeric_field"

    if value_wei < 0 or gas_limit < 0 or gas_price_wei < 0 or tx_block < 0:
        return None, "negative_numeric_field"

    amount_eth = float(value_wei) / 1e18
    # Upper-bound fee using block's effective gasPrice (eth_getBlockReceipts unavailable on free tier)
    fee_eth = float(gas_limit * gas_price_wei) / 1e18

    ts = block_timestamp_utc
    if raw_tx.get("blockTimestamp"):
        try:
            ts = datetime.fromtimestamp(
                _parse_hex_int(raw_tx["blockTimestamp"]), tz=timezone.utc
            )
        except (OSError, OverflowError, ValueError):
            ts = block_timestamp_utc

    return (
        {
            "tx_hash": tx_hash,
            "network": "ethereum",
            "sender_address": sender.lower(),
            "receiver_address": receiver_str.lower(),
            "amount": amount_eth,
            "timestamp": ts,
            "fee": fee_eth,
            "block_number": int(tx_block),
            "asset": "ETH",
        },
        None,
    )


def _detect_etherscan_error(data: Dict[str, Any]) -> Tuple[Optional[str], bool, bool]:
    """Inspect an Etherscan V2 JSON payload.

    Returns `(error_message, is_rate_limit, is_permanent_key_error)`.
    """
    if not isinstance(data, dict):
        return "unexpected_non_dict_payload", False, False

    error_obj = data.get("error")
    result = data.get("result")
    message = str(data.get("message", "") or "")
    result_str = result if isinstance(result, str) else ""
    err_str = str(error_obj.get("message", error_obj)) if isinstance(error_obj, dict) else str(error_obj or "")

    combined = f"{message} {result_str} {err_str}".lower().strip()

    # Permanent key errors
    if any(
        needle in combined
        for needle in (
            "invalid api key",
            "missing/invalid api key",
            "max daily rate limit",
            "daily limit",
            "account suspended",
        )
    ):
        return combined[:200], False, True

    # Transient per-second / burst rate limits
    if any(
        needle in combined
        for needle in (
            "rate limit",
            "max calls per sec",
            "too many requests",
            "busy",
        )
    ):
        return combined[:200], True, False

    # JSON-RPC error
    if error_obj:
        return err_str[:200], False, False

    # Status 0 error (non-proxy format)
    if data.get("status") == "0":
        return (result_str or message or "etherscan_status_0")[:200], False, False

    return None, False, False


@dataclass
class KeyWorkerMetrics:
    """Safe-to-serialize telemetry for one API key worker (never stores raw key)."""

    key_id: str
    masked_key: str
    valid: bool = False
    retired: bool = False
    retire_reason: Optional[str] = None
    validation_latency_ms: float = 0.0
    requests_sent: int = 0
    requests_succeeded: int = 0
    rate_limit_hits: int = 0
    retries: int = 0
    errors: int = 0
    blocks_fetched: int = 0
    txs_collected: int = 0
    current_rps_limit: float = 2.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key_id": self.key_id,
            "masked_key": self.masked_key,
            "valid": self.valid,
            "retired": self.retired,
            "retire_reason": self.retire_reason,
            "validation_latency_ms": round(self.validation_latency_ms, 2),
            "requests_sent": self.requests_sent,
            "requests_succeeded": self.requests_succeeded,
            "rate_limit_hits": self.rate_limit_hits,
            "retries": self.retries,
            "errors": self.errors,
            "blocks_fetched": self.blocks_fetched,
            "txs_collected": self.txs_collected,
            "current_rps_limit": round(self.current_rps_limit, 3),
        }


class KeyRateLimiter:
    """Per-key async interval limiter with gentle adaptive backoff & recovery."""

    def __init__(self, initial_rps: float = 2.0, min_rps: float = 0.5, max_rps: Optional[float] = None):
        self.initial_rps = initial_rps
        self.min_rps = min_rps
        self.max_rps = max(initial_rps, 2.4) if max_rps is None else max_rps
        self.current_rps = min(initial_rps, self.max_rps)
        self._next_allowed = 0.0
        self._consecutive_ok = 0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            interval = 1.0 / max(self.current_rps, self.min_rps)
            wait = self._next_allowed - now
            if wait > 0:
                self._next_allowed = now + wait + interval
            else:
                self._next_allowed = now + interval
        if wait > 0:
            await asyncio.sleep(wait)

    def on_rate_limit(self) -> float:
        self._consecutive_ok = 0
        self.current_rps = max(self.min_rps, self.current_rps * 0.72)
        return self.current_rps

    def on_success(self) -> float:
        self._consecutive_ok += 1
        if self._consecutive_ok >= 15 and self.current_rps < self.initial_rps:
            self.current_rps = min(self.initial_rps, self.current_rps * 1.08)
            self._consecutive_ok = 0
        return self.current_rps


class AdaptiveThrottleGate:
    """Cross-key throttle detector guarding against shared IP or account-level quotas.

    If >= 2 distinct keys encounter rate-limit events within `window_seconds`,
    all workers observe a coordinated pause so we never storm Etherscan.
    """

    def __init__(self, window_seconds: float = 3.0, cooldown_seconds: float = 1.5):
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self._events: Deque[Tuple[float, str]] = deque()
        self._paused_until: float = 0.0
        self.global_cooldowns_triggered: int = 0

    def record_rate_limit(self, key_id: str) -> bool:
        now = time.monotonic()
        self._events.append((now, key_id))
        while self._events and (now - self._events[0][0]) > self.window_seconds:
            self._events.popleft()

        distinct_keys = {kid for _, kid in self._events}
        if len(distinct_keys) >= 2 and len(self._events) >= 3:
            self._paused_until = max(self._paused_until, now + self.cooldown_seconds)
            self.global_cooldowns_triggered += 1
            self._events.clear()
            return True
        return False

    async def wait_if_paused(self) -> None:
        remaining = self._paused_until - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(remaining)


class BlockRangeCoordinator:
    """Allocates strictly non-overlapping block ranges to parallel workers.

    Maintains:
    - Fixed `anchor_end_block` (preserved across checkpoint resumes)
    - `completed_blocks`: set of block numbers already persisted to Parquet
    - `retry_chunks`: chunks returned by a retired worker or transient chunk failure
    - `next_high_block`: monotonically decreasing cursor guaranteeing zero overlap
    """

    def __init__(
        self,
        anchor_end_block: int,
        chunk_size: int = 20,
        min_block: int = 1,
        completed_blocks: Optional[Set[int]] = None,
        next_high_block: Optional[int] = None,
    ):
        self.anchor_end_block = int(anchor_end_block)
        self.chunk_size = max(1, int(chunk_size))
        self.min_block = max(0, int(min_block))
        self.completed_blocks: Set[int] = set(completed_blocks or set())
        self.next_high_block: int = (
            int(next_high_block) if next_high_block is not None else self.anchor_end_block
        )
        self.leased_blocks: Set[int] = set()
        self.retry_chunks: Deque[List[int]] = deque()
        self._lock = asyncio.Lock()

    async def next_chunk(self) -> Optional[List[int]]:
        """Lease the next non-overlapping list of block numbers (descending)."""
        async with self._lock:
            while self.retry_chunks:
                candidate = [
                    b
                    for b in self.retry_chunks.popleft()
                    if b not in self.completed_blocks and b not in self.leased_blocks
                ]
                if candidate:
                    self.leased_blocks.update(candidate)
                    return candidate

            blocks: List[int] = []
            while len(blocks) < self.chunk_size and self.next_high_block >= self.min_block:
                b = self.next_high_block
                self.next_high_block -= 1
                if b in self.completed_blocks or b in self.leased_blocks:
                    continue
                blocks.append(b)

            if not blocks:
                return None
            self.leased_blocks.update(blocks)
            return blocks

    async def mark_completed(self, blocks: Sequence[int]) -> None:
        async with self._lock:
            for b in blocks:
                self.leased_blocks.discard(b)
                self.completed_blocks.add(b)

    async def return_unfinished(self, blocks: Sequence[int]) -> None:
        async with self._lock:
            remaining = []
            for b in blocks:
                self.leased_blocks.discard(b)
                if b not in self.completed_blocks:
                    remaining.append(b)
            if remaining:
                self.retry_chunks.append(remaining)

    def compress_completed_ranges(self) -> List[List[int]]:
        """Compact completed block numbers into sorted `[start, end]` inclusive intervals."""
        if not self.completed_blocks:
            return []
        ordered = sorted(self.completed_blocks)
        ranges: List[List[int]] = []
        start = prev = ordered[0]
        for b in ordered[1:]:
            if b == prev + 1:
                prev = b
            else:
                ranges.append([start, prev])
                start = prev = b
        ranges.append([start, prev])
        return ranges

    @staticmethod
    def expand_completed_ranges(ranges: Sequence[Sequence[int]]) -> Set[int]:
        out: Set[int] = set()
        for pair in ranges:
            if len(pair) == 2:
                lo, hi = int(pair[0]), int(pair[1])
                out.update(range(lo, hi + 1))
        return out


@dataclass
class CollectorConfig:
    env_file: Path
    staging_dir: Path
    checkpoint_path: Path
    report_path: Path
    target_transactions: int = 100_000
    chunk_size_blocks: int = 20
    confirmation_buffer: int = 12
    per_key_rps: float = 2.0
    per_key_concurrency: int = 2
    max_retries: int = 6
    base_backoff_seconds: float = 0.5
    request_timeout_seconds: float = 25.0
    min_block: int = 1
    base_url: str = ETHERSCAN_V2_URL
    chain_id: int = ETH_CHAIN_ID
    progress_interval_seconds: float = 5.0
    max_consecutive_worker_failures: int = 15


class ParallelEthereumCollector:
    """Multi-key asynchronous Ethereum mainnet block collector with Parquet checkpointing."""

    def __init__(
        self,
        config: CollectorConfig,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.config = config
        self.progress_callback = progress_callback
        self._keys: List[Tuple[str, str]] = []  # (key_id, raw_key)
        self._metrics: Dict[str, KeyWorkerMetrics] = {}
        self._limiters: Dict[str, KeyRateLimiter] = {}
        self._throttle_gate = AdaptiveThrottleGate()

        self._seen_hashes: Set[str] = set()
        self._state_lock = asyncio.Lock()
        self._skipped_reasons: Dict[str, int] = {}
        self._duplicate_hashes_skipped: int = 0
        self._failed_blocks: List[int] = []
        self._parquet_files: List[str] = []
        self._chunk_counter: int = 0
        self._total_raw_txs_seen: int = 0

        self.config.staging_dir.mkdir(parents=True, exist_ok=True)
        self.config.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        self.config.report_path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Key loading & live validation
    # ------------------------------------------------------------------
    async def load_and_validate_keys(
        self, session: aiohttp.ClientSession
    ) -> Tuple[List[Tuple[str, str]], int]:
        """Load keys from `env_file` and validate every key against Etherscan V2."""
        raw_keys = load_api_keys_from_env_file(self.config.env_file)
        self._keys = [(f"key_{i}", k) for i, k in enumerate(raw_keys)]

        async def _validate_one(key_id: str, api_key: str) -> Tuple[str, str, Optional[int]]:
            metrics = KeyWorkerMetrics(
                key_id=key_id,
                masked_key=mask_api_key(api_key),
                current_rps_limit=self.config.per_key_rps,
            )
            self._metrics[key_id] = metrics
            self._limiters[key_id] = KeyRateLimiter(initial_rps=self.config.per_key_rps)

            t0 = time.perf_counter()
            params = {
                "chainid": self.config.chain_id,
                "module": "proxy",
                "action": "eth_blockNumber",
                "apikey": api_key,
            }
            try:
                metrics.requests_sent += 1
                async with session.get(self.config.base_url, params=params) as resp:
                    if resp.status != 200:
                        metrics.errors += 1
                        metrics.retired = True
                        metrics.retire_reason = f"validation_http_{resp.status}"
                        return key_id, api_key, None
                    data = await resp.json(content_type=None)
            except Exception as exc:
                metrics.errors += 1
                metrics.retired = True
                metrics.retire_reason = f"validation_exception:{scrub_secrets(str(exc))[:80]}"
                return key_id, api_key, None

            metrics.validation_latency_ms = (time.perf_counter() - t0) * 1000.0
            err, is_rl, is_perm = _detect_etherscan_error(data)
            res = data.get("result")
            if err or not (isinstance(res, str) and res.startswith("0x")):
                metrics.errors += 1
                metrics.retired = is_perm or not is_rl
                metrics.retire_reason = f"validation_failed:{err or 'unexpected_result'}"
                return key_id, api_key, None

            head_block = int(res, 16)
            metrics.valid = True
            metrics.requests_succeeded += 1
            return key_id, api_key, head_block

        results = await asyncio.gather(*[_validate_one(kid, k) for kid, k in self._keys])

        valid_pairs: List[Tuple[str, str]] = []
        head_blocks: List[int] = []
        for kid, key, hb in results:
            m = self._metrics[kid]
            if hb is not None:
                valid_pairs.append((kid, key))
                head_blocks.append(hb)
                logger.info(
                    f"Validated {kid} ({m.masked_key}): OK head_block={hb} ({m.validation_latency_ms:.0f}ms)"
                )
            else:
                logger.warning(
                    f"Key {kid} ({m.masked_key}) failed validation: {m.retire_reason}"
                )

        if not valid_pairs:
            raise RuntimeError("No valid Etherscan API keys available after live validation.")

        return valid_pairs, max(head_blocks)

    # ------------------------------------------------------------------
    # Checkpoint load / atomic save & staging Parquet flush
    # ------------------------------------------------------------------
    def _load_checkpoint(self) -> Optional[Dict[str, Any]]:
        if not self.config.checkpoint_path.exists():
            return None
        try:
            data = json.loads(self.config.checkpoint_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.warning(f"Ignoring unreadable checkpoint {self.config.checkpoint_path}: {exc}")
            return None

    def _restore_seen_hashes_from_staging(self) -> int:
        """Reload previously persisted tx_hashes from staging Parquet files on resume."""
        existing_files = sorted(self.config.staging_dir.glob("chunk_*.parquet"))
        loaded = 0
        self._parquet_files = []
        for pf in existing_files:
            try:
                table = pq.read_table(pf, columns=["tx_hash"])
                col = table.column("tx_hash").to_pylist()
                self._seen_hashes.update(h.lower() for h in col if h)
                loaded += len(col)
                self._parquet_files.append(str(pf))
            except Exception as exc:
                logger.warning(f"Skipping corrupted staging Parquet file {pf.name}: {exc}")
        self._chunk_counter = len(self._parquet_files)
        return loaded

    def _save_checkpoint_atomic(self, coordinator: BlockRangeCoordinator) -> None:
        payload = {
            "updated_at": datetime.utcnow().isoformat() + "Z",
            "anchor_end_block": coordinator.anchor_end_block,
            "next_high_block": coordinator.next_high_block,
            "completed_block_ranges": coordinator.compress_completed_ranges(),
            "completed_blocks_count": len(coordinator.completed_blocks),
            "unique_tx_count": len(self._seen_hashes),
            "target_transactions": self.config.target_transactions,
            "duplicate_hashes_skipped": self._duplicate_hashes_skipped,
            "skipped_reasons": dict(self._skipped_reasons),
            "failed_blocks": list(self._failed_blocks),
            "parquet_files_count": len(self._parquet_files),
            "per_key_metrics": {k: m.to_dict() for k, m in self._metrics.items()},
        }
        tmp_path = self.config.checkpoint_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.config.checkpoint_path)

    def _write_chunk_parquet_atomic(
        self,
        rows: List[Dict[str, Any]],
        block_lo: int,
        block_hi: int,
        chunk_idx: int,
    ) -> Path:
        """Write normalized chunk rows atomically to a Snappy-compressed Parquet part."""
        target = self.config.staging_dir / f"chunk_{chunk_idx:05d}_{block_lo}_{block_hi}.parquet"
        tmp_target = self.config.staging_dir / f".tmp_{chunk_idx:05d}_{block_lo}_{block_hi}.parquet"

        columns = {
            "tx_hash": [r["tx_hash"] for r in rows],
            "network": [r["network"] for r in rows],
            "sender_address": [r["sender_address"] for r in rows],
            "receiver_address": [r["receiver_address"] for r in rows],
            "amount": [r["amount"] for r in rows],
            "timestamp": [r["timestamp"] for r in rows],
            "fee": [r["fee"] for r in rows],
            "block_number": [r["block_number"] for r in rows],
            "asset": [r["asset"] for r in rows],
        }
        table = pa.Table.from_pydict(columns, schema=PA_TRANSACTION_SCHEMA)
        pq.write_table(table, tmp_target, compression="snappy")
        os.replace(tmp_target, target)
        return target

    # ------------------------------------------------------------------
    # Single-block fetch with retries, rate limiting & exponential backoff
    # ------------------------------------------------------------------
    async def _fetch_block(
        self,
        session: aiohttp.ClientSession,
        key_id: str,
        api_key: str,
        block_number: int,
    ) -> Tuple[Optional[Dict[str, Any]], bool]:
        """Fetch one block via `eth_getBlockByNumber(boolean=true)`.

        Returns `(block_dict_or_none, key_permanently_failed)`.
        """
        metrics = self._metrics[key_id]
        limiter = self._limiters[key_id]
        params = {
            "chainid": self.config.chain_id,
            "module": "proxy",
            "action": "eth_getBlockByNumber",
            "tag": hex(block_number),
            "boolean": "true",
            "apikey": api_key,
        }

        for attempt in range(self.config.max_retries):
            await self._throttle_gate.wait_if_paused()
            await limiter.acquire()

            metrics.requests_sent += 1
            try:
                async with session.get(self.config.base_url, params=params) as resp:
                    status = resp.status
                    if status == 429:
                        metrics.rate_limit_hits += 1
                        metrics.retries += 1
                        metrics.current_rps_limit = limiter.on_rate_limit()
                        self._throttle_gate.record_rate_limit(key_id)
                        backoff = self.config.base_backoff_seconds * (2 ** attempt) + random.uniform(0.05, 0.35)
                        await asyncio.sleep(min(backoff, 15.0))
                        continue
                    if status >= 500:
                        metrics.errors += 1
                        metrics.retries += 1
                        backoff = self.config.base_backoff_seconds * (2 ** attempt) + random.uniform(0.05, 0.35)
                        await asyncio.sleep(min(backoff, 15.0))
                        continue
                    if status != 200:
                        metrics.errors += 1
                        body = await resp.text()
                        logger.warning(
                            f"[{key_id}] HTTP {status} for block {block_number}: {scrub_secrets(body[:120])}"
                        )
                        return None, False
                    data = await resp.json(content_type=None)
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                metrics.errors += 1
                metrics.retries += 1
                backoff = self.config.base_backoff_seconds * (2 ** attempt) + random.uniform(0.05, 0.35)
                if attempt == self.config.max_retries - 1:
                    logger.warning(
                        f"[{key_id}] Network/timeout error on block {block_number} after retries: "
                        f"{scrub_secrets(str(exc))[:120]}"
                    )
                    return None, False
                await asyncio.sleep(min(backoff, 15.0))
                continue

            err, is_rl, is_perm = _detect_etherscan_error(data)
            if is_perm:
                metrics.errors += 1
                metrics.retired = True
                metrics.retire_reason = err or "permanent_key_error"
                logger.error(f"[{key_id}] ({metrics.masked_key}) retired: {metrics.retire_reason}")
                return None, True

            if is_rl:
                metrics.rate_limit_hits += 1
                metrics.retries += 1
                metrics.current_rps_limit = limiter.on_rate_limit()
                triggered = self._throttle_gate.record_rate_limit(key_id)
                if triggered:
                    logger.warning(
                        f"AdaptiveThrottleGate triggered global cooldown "
                        f"({self._throttle_gate.cooldown_seconds}s) after multi-key rate limits"
                    )
                backoff = self.config.base_backoff_seconds * (2 ** attempt) + random.uniform(0.1, 0.4)
                await asyncio.sleep(min(backoff, 15.0))
                continue

            if err:
                metrics.errors += 1
                metrics.retries += 1
                backoff = self.config.base_backoff_seconds * (2 ** attempt) + random.uniform(0.05, 0.25)
                if attempt == self.config.max_retries - 1:
                    logger.warning(f"[{key_id}] API error on block {block_number}: {err}")
                    return None, False
                await asyncio.sleep(min(backoff, 10.0))
                continue

            block = data.get("result")
            if isinstance(block, dict) and "transactions" in block:
                metrics.requests_succeeded += 1
                metrics.current_rps_limit = limiter.on_success()
                return block, False

            # Rare transient null block result
            metrics.retries += 1
            await asyncio.sleep(self.config.base_backoff_seconds * (2 ** attempt))

        return None, False

    # ------------------------------------------------------------------
    # Worker loop & progress reporter
    # ------------------------------------------------------------------
    async def _worker_loop(
        self,
        session: aiohttp.ClientSession,
        key_id: str,
        api_key: str,
        coordinator: BlockRangeCoordinator,
        stop_event: asyncio.Event,
    ) -> None:
        metrics = self._metrics[key_id]
        consecutive_failures = 0

        while not stop_event.is_set() and not metrics.retired:
            if len(self._seen_hashes) >= self.config.target_transactions:
                stop_event.set()
                break

            chunk = await coordinator.next_chunk()
            if not chunk:
                break

            chunk_rows: List[Dict[str, Any]] = []
            chunk_completed_blocks: List[int] = []
            chunk_failed_blocks: List[int] = []
            chunk_skipped: Dict[str, int] = {}
            chunk_raw_seen = 0
            retired_mid_chunk = False
            unfinished_blocks: List[int] = []

            conc = max(1, int(self.config.per_key_concurrency))
            if conc == 1:
                for idx, block_num in enumerate(chunk):
                    if metrics.retired:
                        unfinished_blocks.extend(chunk[idx:])
                        retired_mid_chunk = True
                        break

                    block_data, perm_fail = await self._fetch_block(
                        session, key_id, api_key, block_num
                    )
                    if perm_fail:
                        unfinished_blocks.extend(chunk[idx:])
                        retired_mid_chunk = True
                        break

                    if block_data is None:
                        chunk_failed_blocks.append(block_num)
                        consecutive_failures += 1
                        if consecutive_failures >= self.config.max_consecutive_worker_failures:
                            metrics.retired = True
                            metrics.retire_reason = "too_many_consecutive_failures"
                            unfinished_blocks.extend(chunk[idx + 1 :])
                            retired_mid_chunk = True
                            break
                        continue

                    consecutive_failures = 0
                    metrics.blocks_fetched += 1
                    chunk_completed_blocks.append(block_num)

                    try:
                        block_ts = datetime.fromtimestamp(
                            _parse_hex_int(block_data.get("timestamp"), 0), tz=timezone.utc
                        )
                    except (OSError, OverflowError, ValueError):
                        block_ts = datetime.now(timezone.utc)

                    txs = block_data.get("transactions") or []
                    chunk_raw_seen += len(txs)
                    for raw_tx in txs:
                        std, skip_reason = normalize_etherscan_block_tx(
                            raw_tx, block_number=block_num, block_timestamp_utc=block_ts
                        )
                        if skip_reason or std is None:
                            reason = skip_reason or "unknown"
                            chunk_skipped[reason] = chunk_skipped.get(reason, 0) + 1
                        else:
                            chunk_rows.append(std)
            else:
                sem = asyncio.Semaphore(conc)

                async def _fetch_one_in_chunk(bn: int):
                    if metrics.retired:
                        return bn, None, True, True  # skipped due to retirement
                    async with sem:
                        if metrics.retired:
                            return bn, None, True, True
                        bdata, pfail = await self._fetch_block(session, key_id, api_key, bn)
                        return bn, bdata, pfail, False

                fetch_results = await asyncio.gather(*[_fetch_one_in_chunk(b) for b in chunk])
                for bn, block_data, perm_fail, was_skipped in fetch_results:
                    if was_skipped or perm_fail:
                        unfinished_blocks.append(bn)
                        retired_mid_chunk = True
                        continue
                    if block_data is None:
                        chunk_failed_blocks.append(bn)
                        consecutive_failures += 1
                        continue

                    consecutive_failures = 0
                    metrics.blocks_fetched += 1
                    chunk_completed_blocks.append(bn)

                    try:
                        block_ts = datetime.fromtimestamp(
                            _parse_hex_int(block_data.get("timestamp"), 0), tz=timezone.utc
                        )
                    except (OSError, OverflowError, ValueError):
                        block_ts = datetime.now(timezone.utc)

                    txs = block_data.get("transactions") or []
                    chunk_raw_seen += len(txs)
                    for raw_tx in txs:
                        std, skip_reason = normalize_etherscan_block_tx(
                            raw_tx, block_number=bn, block_timestamp_utc=block_ts
                        )
                        if skip_reason or std is None:
                            reason = skip_reason or "unknown"
                            chunk_skipped[reason] = chunk_skipped.get(reason, 0) + 1
                        else:
                            chunk_rows.append(std)

                if consecutive_failures >= self.config.max_consecutive_worker_failures:
                    metrics.retired = True
                    metrics.retire_reason = "too_many_consecutive_failures"
                    retired_mid_chunk = True

            if unfinished_blocks:
                await coordinator.return_unfinished(unfinished_blocks)

            # Deduplicate against global seen set, flush Parquet atomically, update checkpoint
            async with self._state_lock:
                self._total_raw_txs_seen += chunk_raw_seen
                for k, v in chunk_skipped.items():
                    self._skipped_reasons[k] = self._skipped_reasons.get(k, 0) + v

                unique_rows: List[Dict[str, Any]] = []
                for row in chunk_rows:
                    h = row["tx_hash"]
                    if h in self._seen_hashes:
                        self._duplicate_hashes_skipped += 1
                    else:
                        self._seen_hashes.add(h)
                        unique_rows.append(row)

                if unique_rows:
                    self._chunk_counter += 1
                    block_lo = min(chunk_completed_blocks) if chunk_completed_blocks else min(chunk)
                    block_hi = max(chunk_completed_blocks) if chunk_completed_blocks else max(chunk)
                    out_path = self._write_chunk_parquet_atomic(
                        unique_rows, block_lo, block_hi, self._chunk_counter
                    )
                    self._parquet_files.append(str(out_path))
                    metrics.txs_collected += len(unique_rows)

                if chunk_completed_blocks:
                    await coordinator.mark_completed(chunk_completed_blocks)
                if chunk_failed_blocks:
                    # Release from leased set and record in failed_blocks
                    for fb in chunk_failed_blocks:
                        coordinator.leased_blocks.discard(fb)
                    self._failed_blocks.extend(chunk_failed_blocks)

                self._save_checkpoint_atomic(coordinator)

                if len(self._seen_hashes) >= self.config.target_transactions:
                    stop_event.set()

            if retired_mid_chunk:
                break

    async def _progress_loop(
        self,
        coordinator: BlockRangeCoordinator,
        stop_event: asyncio.Event,
        started_monotonic: float,
        initial_tx_count: int,
    ) -> None:
        while not stop_event.is_set():
            await asyncio.sleep(self.config.progress_interval_seconds)
            elapsed = max(time.monotonic() - started_monotonic, 1e-3)
            unique_total = len(self._seen_hashes)
            session_new = unique_total - initial_tx_count
            tx_per_sec = session_new / elapsed
            total_reqs = sum(m.requests_sent for m in self._metrics.values())
            total_rl = sum(m.rate_limit_hits for m in self._metrics.values())
            active_keys = sum(1 for m in self._metrics.values() if m.valid and not m.retired)
            remaining = max(0, self.config.target_transactions - unique_total)
            eta_sec = (remaining / tx_per_sec) if tx_per_sec > 0 else None
            pct = min(100.0, (unique_total / max(self.config.target_transactions, 1)) * 100.0)

            snapshot = {
                "unique_txs": unique_total,
                "target_txs": self.config.target_transactions,
                "progress_pct": round(pct, 2),
                "completed_blocks": len(coordinator.completed_blocks),
                "active_keys": active_keys,
                "tx_per_sec": round(tx_per_sec, 1),
                "req_per_sec": round(total_reqs / elapsed, 2),
                "rate_limit_hits": total_rl,
                "elapsed_seconds": round(elapsed, 1),
                "eta_seconds": round(eta_sec, 1) if eta_sec is not None else None,
            }
            eta_str = f"{eta_sec:.0f}s" if eta_sec is not None else "n/a"
            logger.info(
                f"[ETH-100K] {unique_total:,}/{self.config.target_transactions:,} ({pct:.1f}%) | "
                f"blocks={len(coordinator.completed_blocks)} | {tx_per_sec:.0f} tx/s ({total_reqs/elapsed:.1f} req/s) | "
                f"keys={active_keys} | rl_hits={total_rl} | ETA={eta_str}"
            )
            if self.progress_callback:
                self.progress_callback(snapshot)

    # ------------------------------------------------------------------
    # Orchestrator entrypoint
    # ------------------------------------------------------------------
    async def collect(self, resume: bool = True) -> Dict[str, Any]:
        """Execute parallel multi-key Ethereum transaction collection to Parquet."""
        started_iso = datetime.utcnow().isoformat() + "Z"
        started_mono = time.monotonic()

        connector = aiohttp.TCPConnector(limit=32, limit_per_host=32, ttl_dns_cache=300)
        timeout = aiohttp.ClientTimeout(total=self.config.request_timeout_seconds)

        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            valid_keys, live_head_block = await self.load_and_validate_keys(session)

            # Restore checkpoint if resuming
            checkpoint = self._load_checkpoint() if resume else None
            if checkpoint:
                anchor_end_block = int(
                    checkpoint.get("anchor_end_block", live_head_block - self.config.confirmation_buffer)
                )
                completed_blocks = BlockRangeCoordinator.expand_completed_ranges(
                    checkpoint.get("completed_block_ranges", [])
                )
                next_high_block = int(checkpoint.get("next_high_block", anchor_end_block))
                self._duplicate_hashes_skipped = int(checkpoint.get("duplicate_hashes_skipped", 0))
                self._skipped_reasons = dict(checkpoint.get("skipped_reasons", {}))
                self._failed_blocks = list(checkpoint.get("failed_blocks", []))
                restored_count = self._restore_seen_hashes_from_staging()
                logger.info(
                    f"Resumed from checkpoint: anchor_end={anchor_end_block}, "
                    f"completed_blocks={len(completed_blocks)}, restored_unique_txs={len(self._seen_hashes)} "
                    f"(rows_loaded={restored_count})"
                )
            else:
                # Fresh run: clear any stale staging parts
                for old_pf in self.config.staging_dir.glob("chunk_*.parquet"):
                    old_pf.unlink(missing_ok=True)
                anchor_end_block = live_head_block - self.config.confirmation_buffer
                completed_blocks = set()
                next_high_block = anchor_end_block
                logger.info(
                    f"Starting fresh collection: live_head={live_head_block}, "
                    f"anchor_end={anchor_end_block} (buffer={self.config.confirmation_buffer}), "
                    f"valid_keys={len(valid_keys)}, target={self.config.target_transactions:,} txs"
                )

            initial_tx_count = len(self._seen_hashes)
            coordinator = BlockRangeCoordinator(
                anchor_end_block=anchor_end_block,
                chunk_size=self.config.chunk_size_blocks,
                min_block=self.config.min_block,
                completed_blocks=completed_blocks,
                next_high_block=next_high_block,
            )

            stop_event = asyncio.Event()
            if len(self._seen_hashes) >= self.config.target_transactions:
                stop_event.set()
            else:
                progress_task = asyncio.create_task(
                    self._progress_loop(coordinator, stop_event, started_mono, initial_tx_count)
                )
                worker_tasks = [
                    asyncio.create_task(
                        self._worker_loop(session, kid, key, coordinator, stop_event)
                    )
                    for kid, key in valid_keys
                ]
                try:
                    await asyncio.gather(*worker_tasks)
                finally:
                    stop_event.set()
                    progress_task.cancel()
                    try:
                        await progress_task
                    except asyncio.CancelledError:
                        pass

        elapsed = round(time.monotonic() - started_mono, 3)
        completed_sorted = sorted(coordinator.completed_blocks)
        staging_bytes = sum(
            Path(p).stat().st_size for p in self._parquet_files if Path(p).exists()
        )
        total_requests = sum(m.requests_sent for m in self._metrics.values())
        total_succeeded = sum(m.requests_succeeded for m in self._metrics.values())
        total_rl_hits = sum(m.rate_limit_hits for m in self._metrics.values())
        total_retries = sum(m.retries for m in self._metrics.values())
        session_new_txs = len(self._seen_hashes) - initial_tx_count

        summary: Dict[str, Any] = {
            "started_at": started_iso,
            "completed_at": datetime.utcnow().isoformat() + "Z",
            "duration_seconds": elapsed,
            "provider": "Etherscan API V2 (Ethereum Mainnet, chainid=1)",
            "endpoint": "module=proxy&action=eth_getBlockByNumber&boolean=true",
            "fee_methodology": (
                "upper_bound_gas_limit_x_effective_gas_price "
                "(Etherscan V2 free tier omits eth_getBlockReceipts; tx.gasPrice equals effectiveGasPrice)"
            ),
            "keys_loaded": len(self._keys),
            "keys_validated": len(valid_keys),
            "keys_retired": sum(1 for m in self._metrics.values() if m.retired),
            "per_key_rps_target": self.config.per_key_rps,
            "target_transactions": self.config.target_transactions,
            "unique_transactions_collected": len(self._seen_hashes),
            "session_new_transactions": session_new_txs,
            "raw_transactions_inspected_this_session": self._total_raw_txs_seen,
            "duplicate_hashes_skipped": self._duplicate_hashes_skipped,
            "skipped_reasons": dict(self._skipped_reasons),
            "blocks_fetched_total": len(completed_sorted),
            "block_range_min": completed_sorted[0] if completed_sorted else None,
            "block_range_max": completed_sorted[-1] if completed_sorted else None,
            "failed_blocks_count": len(self._failed_blocks),
            "failed_blocks": list(self._failed_blocks[:50]),
            "total_api_requests": total_requests,
            "total_api_succeeded": total_succeeded,
            "total_rate_limit_hits": total_rl_hits,
            "total_retries": total_retries,
            "global_cooldowns_triggered": self._throttle_gate.global_cooldowns_triggered,
            "effective_tx_per_sec": round(session_new_txs / max(elapsed, 1e-3), 2),
            "effective_req_per_sec": round(total_requests / max(elapsed, 1e-3), 2),
            "staging_dir": str(self.config.staging_dir),
            "staging_parquet_files": len(self._parquet_files),
            "staging_parquet_bytes": staging_bytes,
            "staging_parquet_mb": round(staging_bytes / (1024 * 1024), 3),
            "checkpoint_path": str(self.config.checkpoint_path),
            "per_key_metrics": [m.to_dict() for m in self._metrics.values()],
        }

        self.config.report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary


def validate_parquet_dataset_with_spark(
    processor: TransactionProcessor,
    network: str = "ethereum",
) -> Dict[str, Any]:
    """Run distributed Spark SQL data-quality validation over stored Parquet transactions."""
    from pyspark.sql import functions as F

    tx_df = processor.read_transactions_df(network=network).cache()
    try:
        total_rows = tx_df.count()
        unique_tx_hashes = tx_df.select("tx_hash").distinct().count()
        unique_senders = tx_df.select("sender_address").distinct().count()
        unique_receivers = tx_df.select("receiver_address").distinct().count()
        unique_wallets = (
            tx_df.select(F.col("sender_address").alias("addr"))
            .union(tx_df.select(F.col("receiver_address").alias("addr")))
            .distinct()
            .count()
        )

        checks = tx_df.agg(
            F.sum(F.when(F.col("tx_hash").isNull() | (F.length("tx_hash") == 0), 1).otherwise(0)).alias("null_tx_hash"),
            F.sum(F.when(~F.col("sender_address").rlike("^0x[0-9a-f]{40}$"), 1).otherwise(0)).alias("invalid_sender_format"),
            F.sum(F.when(~F.col("receiver_address").rlike("^0x[0-9a-f]{40}$"), 1).otherwise(0)).alias("invalid_receiver_format"),
            F.sum(F.when(F.col("amount").isNull() | (F.col("amount") < 0), 1).otherwise(0)).alias("invalid_amount"),
            F.sum(F.when(F.col("fee").isNull() | (F.col("fee") < 0), 1).otherwise(0)).alias("invalid_fee"),
            F.sum(F.when(F.col("timestamp").isNull(), 1).otherwise(0)).alias("null_timestamp"),
            F.sum(F.when(F.col("block_number").isNull() | (F.col("block_number") <= 0), 1).otherwise(0)).alias("invalid_block"),
            F.min("block_number").alias("min_block"),
            F.max("block_number").alias("max_block"),
            F.min("timestamp").alias("earliest_ts"),
            F.max("timestamp").alias("latest_ts"),
            F.sum("amount").alias("total_eth_volume"),
            F.avg("amount").alias("avg_eth_amount"),
            F.max("amount").alias("max_eth_amount"),
            F.sum("fee").alias("total_fee_eth"),
        ).collect()[0]
    finally:
        tx_df.unpersist()

    duplicate_rows = int(total_rows - unique_tx_hashes)
    all_checks_passed = (
        duplicate_rows == 0
        and int(checks["null_tx_hash"] or 0) == 0
        and int(checks["invalid_sender_format"] or 0) == 0
        and int(checks["invalid_receiver_format"] or 0) == 0
        and int(checks["invalid_amount"] or 0) == 0
        and int(checks["invalid_fee"] or 0) == 0
        and int(checks["null_timestamp"] or 0) == 0
        and int(checks["invalid_block"] or 0) == 0
    )

    return {
        "network": network,
        "all_checks_passed": all_checks_passed,
        "total_rows": int(total_rows),
        "unique_tx_hashes": int(unique_tx_hashes),
        "duplicate_rows": duplicate_rows,
        "unique_senders": int(unique_senders),
        "unique_receivers": int(unique_receivers),
        "unique_wallets": int(unique_wallets),
        "min_block": int(checks["min_block"]) if checks["min_block"] is not None else None,
        "max_block": int(checks["max_block"]) if checks["max_block"] is not None else None,
        "earliest_timestamp": checks["earliest_ts"].isoformat() if checks["earliest_ts"] else None,
        "latest_timestamp": checks["latest_ts"].isoformat() if checks["latest_ts"] else None,
        "total_eth_volume": round(float(checks["total_eth_volume"] or 0.0), 6),
        "avg_eth_amount": round(float(checks["avg_eth_amount"] or 0.0), 6),
        "max_eth_amount": round(float(checks["max_eth_amount"] or 0.0), 6),
        "total_fee_eth": round(float(checks["total_fee_eth"] or 0.0), 6),
        "quality_violations": {
            "null_tx_hash": int(checks["null_tx_hash"] or 0),
            "invalid_sender_format": int(checks["invalid_sender_format"] or 0),
            "invalid_receiver_format": int(checks["invalid_receiver_format"] or 0),
            "invalid_amount": int(checks["invalid_amount"] or 0),
            "invalid_fee": int(checks["invalid_fee"] or 0),
            "null_timestamp": int(checks["null_timestamp"] or 0),
            "invalid_block": int(checks["invalid_block"] or 0),
        },
    }
