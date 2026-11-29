"""
Unit and offline integration tests for the parallel Ethereum transaction collector.

Tests:
1. Secure key loading, deduplication, format validation, masking, and secret scrubbing.
2. Non-overlapping block-range chunk allocation, completion tracking, and unfinished return.
3. Normalization into BlockWeave's canonical schema (including contract creation handling).
4. Mocked async parallel collection with rate-limit retries, permanent key retirement,
   cross-chunk deduplication, atomic Parquet writing, and checkpoint resume.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pyarrow.parquet as pq
import pytest

from src.bigdata.eth_parallel_collector import (
    BlockRangeCoordinator,
    CollectorConfig,
    ParallelEthereumCollector,
    load_api_keys_from_env_file,
    mask_api_key,
    normalize_etherscan_block_tx,
    scrub_secrets,
)


def _fake_key(idx: int) -> str:
    return f"TESTKEY{idx:02d}ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:34]


def _make_fake_block(block_num: int, tx_count: int = 5, include_contract_create: bool = False) -> Dict[str, Any]:
    txs = []
    for i in range(tx_count):
        tx_hash = f"0x{block_num:016x}{i:048x}"
        sender = f"0x{(block_num * 100 + i):040x}"
        receiver = None if (include_contract_create and i == 0) else f"0x{(block_num * 200 + i + 1):040x}"
        txs.append(
            {
                "hash": tx_hash,
                "from": sender,
                "to": receiver,
                "value": hex(int(0.25 * 1e18)),
                "gas": hex(21000),
                "gasPrice": hex(20_000_000_000),
                "blockNumber": hex(block_num),
                "blockTimestamp": hex(1750000000 + block_num),
            }
        )
    return {
        "number": hex(block_num),
        "timestamp": hex(1750000000 + block_num),
        "transactions": txs,
    }


def test_key_loading_masking_and_scrubbing(tmp_path: Path):
    k1 = _fake_key(1)
    k2 = _fake_key(2)
    env_file = tmp_path / "eth.env"
    env_file.write_text(
        f"# comment line\n\n{k1}\nETH_KEY_2={k2}\n{k1}\nbad_short_key\n",
        encoding="utf-8",
    )

    loaded = load_api_keys_from_env_file(env_file)
    assert loaded == [k1, k2]
    assert mask_api_key(k1) == f"{k1[:4]}...{k1[-4:]}"
    assert k1 not in mask_api_key(k1)

    leaked = f"GET https://api.etherscan.io/v2/api?chainid=1&apikey={k1}&action=eth_blockNumber"
    scrubbed = scrub_secrets(leaked)
    assert k1 not in scrubbed
    assert "apikey=***REDACTED***" in scrubbed


@pytest.mark.asyncio
async def test_non_overlapping_block_range_coordinator():
    coord = BlockRangeCoordinator(anchor_end_block=1000, chunk_size=10, min_block=951)
    seen_blocks: List[int] = []
    chunks = []
    while True:
        c = await coord.next_chunk()
        if not c:
            break
        chunks.append(c)
        seen_blocks.extend(c)

    # Zero overlap and full coverage of [951..1000]
    assert len(seen_blocks) == 50
    assert len(set(seen_blocks)) == 50
    assert min(seen_blocks) == 951
    assert max(seen_blocks) == 1000

    # Return one chunk unfinished and verify it is re-issued
    await coord.return_unfinished(chunks[0])
    reissued = await coord.next_chunk()
    assert reissued == chunks[0]

    await coord.mark_completed(reissued)
    ranges = coord.compress_completed_ranges()
    assert ranges == [[991, 1000]]
    assert BlockRangeCoordinator.expand_completed_ranges(ranges) == set(range(991, 1001))


def test_normalize_etherscan_block_tx():
    ts = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    block = _make_fake_block(20_000_000, tx_count=2, include_contract_create=True)

    # First tx has to=None -> cleanly skipped as contract_creation_null_to
    rec0, err0 = normalize_etherscan_block_tx(block["transactions"][0], 20_000_000, ts)
    assert rec0 is None
    assert err0 == "contract_creation_null_to"

    # Second tx is valid -> normalized to exact BlockWeave schema
    rec1, err1 = normalize_etherscan_block_tx(block["transactions"][1], 20_000_000, ts)
    assert err1 is None
    assert rec1 is not None
    assert rec1["network"] == "ethereum"
    assert rec1["asset"] == "ETH"
    assert rec1["block_number"] == 20_000_000
    assert pytest.approx(rec1["amount"], rel=1e-9) == 0.25
    assert pytest.approx(rec1["fee"], rel=1e-9) == (21000 * 20_000_000_000) / 1e18
    assert rec1["timestamp"].tzinfo == timezone.utc


class _FakeResponse:
    def __init__(self, status: int, payload: Dict[str, Any]):
        self.status = status
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        return json.dumps(self._payload)


class _FakeSession:
    """Simulates Etherscan V2 with transient rate-limit hits and one retired key."""

    def __init__(self, head_block: int, bad_key: str, rl_once_blocks: set[int]):
        self.head_block = head_block
        self.bad_key = bad_key
        self.rl_once_blocks = set(rl_once_blocks)
        self.calls = 0

    def get(self, url: str, params: Dict[str, Any]):
        self.calls += 1
        apikey = params["apikey"]
        action = params["action"]

        if action == "eth_blockNumber":
            if apikey == self.bad_key:
                return _FakeResponse(200, {"status": "0", "message": "NOTOK", "result": "Invalid API Key"})
            return _FakeResponse(200, {"jsonrpc": "2.0", "id": 1, "result": hex(self.head_block)})

        if action == "eth_getBlockByNumber":
            bn = int(params["tag"], 16)
            if bn in self.rl_once_blocks:
                self.rl_once_blocks.remove(bn)
                return _FakeResponse(
                    200,
                    {
                        "status": "0",
                        "message": "NOTOK",
                        "result": "Max calls per sec rate limit reached (3/sec)",
                    },
                )
            return _FakeResponse(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": _make_fake_block(bn, tx_count=5, include_contract_create=True),
                },
            )

        return _FakeResponse(404, {"error": "unknown"})


@pytest.mark.asyncio
async def test_parallel_collect_retry_checkpoint_and_resume(tmp_path: Path, monkeypatch):
    keys = [_fake_key(i) for i in range(4)]
    env_file = tmp_path / "eth.env"
    env_file.write_text("\n".join(keys), encoding="utf-8")

    staging_dir = tmp_path / "staging"
    checkpoint_path = tmp_path / "checkpoint.json"
    report_path = tmp_path / "report.json"

    fake_session = _FakeSession(
        head_block=1012,
        bad_key=keys[3],  # Key 3 fails validation; keys 0..2 handle all work
        rl_once_blocks={1000, 995},  # Trigger transient rate-limit retries
    )

    class _SessionCM:
        async def __aenter__(self):
            return fake_session

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("aiohttp.ClientSession", lambda *a, **kw: _SessionCM())

    # Phase 1: Collect first 40 unique txs (4 valid txs/block -> ~10 blocks)
    cfg1 = CollectorConfig(
        env_file=env_file,
        staging_dir=staging_dir,
        checkpoint_path=checkpoint_path,
        report_path=report_path,
        target_transactions=40,
        chunk_size_blocks=4,
        confirmation_buffer=12,
        per_key_rps=50.0,
        base_backoff_seconds=0.01,
        progress_interval_seconds=60.0,
    )
    collector1 = ParallelEthereumCollector(cfg1)
    summary1 = await collector1.collect(resume=False)

    assert summary1["keys_loaded"] == 4
    assert summary1["keys_validated"] == 3
    assert summary1["unique_transactions_collected"] >= 40
    assert summary1["total_rate_limit_hits"] >= 1
    assert summary1["skipped_reasons"].get("contract_creation_null_to", 0) >= 10
    assert checkpoint_path.exists()

    # Verify raw keys NEVER appear in checkpoint or report
    report_text = report_path.read_text(encoding="utf-8")
    ckpt_text = checkpoint_path.read_text(encoding="utf-8")
    for k in keys:
        assert k not in report_text
        assert k not in ckpt_text

    # Phase 2: Resume with higher target -> should skip completed blocks & reach new target with 0 duplicates
    next_target = summary1["unique_transactions_collected"] + 40
    cfg2 = CollectorConfig(
        env_file=env_file,
        staging_dir=staging_dir,
        checkpoint_path=checkpoint_path,
        report_path=report_path,
        target_transactions=next_target,
        chunk_size_blocks=4,
        confirmation_buffer=12,
        per_key_rps=200.0,
        base_backoff_seconds=0.01,
        progress_interval_seconds=60.0,
    )
    collector2 = ParallelEthereumCollector(cfg2)
    summary2 = await collector2.collect(resume=True)

    assert summary2["unique_transactions_collected"] >= next_target
    assert summary2["unique_transactions_collected"] > summary1["unique_transactions_collected"]

    # Read all Parquet parts and verify zero duplicate tx_hashes
    table = pq.read_table(staging_dir)
    hashes = table.column("tx_hash").to_pylist()
    assert len(hashes) == len(set(hashes))
    assert len(hashes) == summary2["unique_transactions_collected"]
