"""Tests for Hadoop HDFS client, transaction validation, and incremental Parquet ingestion."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from src.bigdata.hdfs_client import HDFSClient
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import (
    TransactionProcessor,
    standardize_transaction_record,
    validate_blockchain_address,
)
from src.blockchain.base import Transaction


def test_validate_blockchain_addresses_multichain():
    assert validate_blockchain_address("0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "ethereum")
    assert validate_blockchain_address("0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "bnb")
    assert validate_blockchain_address("0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "polygon")
    assert not validate_blockchain_address("0xinvalid", "ethereum")

    assert validate_blockchain_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4", "bitcoin")
    assert validate_blockchain_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "bitcoin")
    assert not validate_blockchain_address("0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "bitcoin")

    assert validate_blockchain_address("TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "tron")
    assert not validate_blockchain_address("invalid_tron", "tron")


def test_standardize_transaction_record_validation_and_malformed_rejection():
    valid_tx = Transaction(
        tx_hash="0x" + "a" * 64,
        from_address="0x" + "1" * 40,
        to_address="0x" + "2" * 40,
        value=1.25,
        timestamp=datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc),
        block_number=20_000_000,
        fee=0.002,
        confirmations=12,
        status="success",
        asset="ETH",
    )
    std, err = standardize_transaction_record(valid_tx, default_network="ethereum")
    assert err is None
    assert std["network"] == "ethereum"
    assert std["sender_address"] == "0x" + "1" * 40
    assert std["amount"] == pytest.approx(1.25)

    # Reject negative amount
    _, err_neg = standardize_transaction_record(
        {
            "tx_hash": "0x" + "b" * 64,
            "network": "ethereum",
            "sender_address": "0x" + "1" * 40,
            "receiver_address": "0x" + "2" * 40,
            "amount": -5.0,
            "timestamp": "2026-10-01T12:00:00Z",
        }
    )
    assert err_neg == "negative_or_nan_amount"

    # Reject missing tx_hash
    _, err_hash = standardize_transaction_record(
        {
            "network": "ethereum",
            "sender_address": "0x" + "1" * 40,
            "receiver_address": "0x" + "2" * 40,
            "amount": 1.0,
            "timestamp": "2026-10-01T12:00:00Z",
        }
    )
    assert err_hash == "missing_tx_hash"

    # Reject unsupported network
    _, err_net = standardize_transaction_record(
        {
            "tx_hash": "0x" + "c" * 64,
            "network": "dogecoin_unsupported",
            "sender_address": "0x" + "1" * 40,
            "receiver_address": "0x" + "2" * 40,
            "amount": 1.0,
            "timestamp": "2026-10-01T12:00:00Z",
        }
    )
    assert err_net.startswith("unsupported_network")


def test_hdfs_client_local_fallback_and_webhdfs_mock(tmp_path):
    # Offline HDFS falls back honestly to local storage
    client = HDFSClient(
        webhdfs_url="http://127.0.0.1:19999",
        local_fallback_dir=str(tmp_path / "hdfs_local"),
        allow_local_fallback=True,
        timeout_seconds=1,
    )
    status = client.get_status(force_refresh=True)
    assert status["hdfs_connected"] is False
    assert status["storage_backend"] == "local_fallback"

    client.write_json("metadata/test.json", {"ok": True})
    assert client.exists("metadata/test.json")
    assert client.read_json("metadata/test.json") == {"ok": True}
    stats = client.get_directory_stats("metadata")
    assert stats.file_count >= 1
    assert stats.total_bytes > 0

    # Verify WebHDFS REST path when NameNode responds 200
    mock_session = MagicMock()
    ok_resp = MagicMock(status_code=200)
    ok_resp.json.return_value = {"FileStatuses": {"FileStatus": []}}
    mock_session.get.return_value = ok_resp
    client._session = mock_session
    assert client.is_hdfs_available(force_refresh=True) is True
    assert client.resolve_spark_path("raw/transactions_parquet").startswith("hdfs://")


def test_incremental_parquet_ingestion_deduplication(tmp_path):
    hdfs = HDFSClient(
        webhdfs_url="http://127.0.0.1:19999",
        local_fallback_dir=str(tmp_path / "bigdata"),
        allow_local_fallback=True,
        timeout_seconds=1,
    )
    spark = get_spark_session()
    processor = TransactionProcessor(hdfs_client=hdfs, spark_session=spark)

    batch_1 = [
        {
            "tx_hash": "0x" + "1" * 64,
            "network": "ethereum",
            "sender_address": "0x" + "a" * 40,
            "receiver_address": "0x" + "b" * 40,
            "amount": 2.5,
            "timestamp": "2026-10-01T10:00:00Z",
            "fee": 0.001,
            "block_number": 20_000_001,
        },
        {
            "tx_hash": "0x" + "2" * 64,
            "network": "ethereum",
            "sender_address": "0x" + "b" * 40,
            "receiver_address": "0x" + "c" * 40,
            "amount": 1.0,
            "timestamp": "2026-10-01T11:00:00Z",
            "fee": 0.001,
            "block_number": 20_000_005,
        },
        # Malformed record that must be rejected cleanly
        {
            "tx_hash": "0x" + "3" * 64,
            "network": "ethereum",
            "sender_address": "not_an_address",
            "receiver_address": "0x" + "c" * 40,
            "amount": 1.0,
            "timestamp": "2026-10-01T11:30:00Z",
        },
    ]

    res1 = processor.ingest_transactions(batch_1, source_label="test_batch_1")
    assert res1["valid_count"] == 2
    assert res1["rejected_count"] == 1
    assert res1["new_records_ingested"] == 2
    assert res1["duplicate_records_skipped"] == 0

    # Re-ingest batch_1 + 1 genuinely new transaction -> incremental dedup skips the 2 existing ones
    batch_2 = batch_1[:2] + [
        {
            "tx_hash": "0x" + "4" * 64,
            "network": "ethereum",
            "sender_address": "0x" + "c" * 40,
            "receiver_address": "0x" + "a" * 40,
            "amount": 0.75,
            "timestamp": "2026-10-01T12:00:00Z",
            "fee": 0.002,
            "block_number": 20_000_010,
        }
    ]
    res2 = processor.ingest_transactions(batch_2, source_label="test_batch_2")
    assert res2["new_records_ingested"] == 1
    assert res2["duplicate_records_skipped"] == 2

    df = processor.read_transactions_df(network="ethereum")
    assert df.count() == 3
    state = processor.get_ingestion_state()
    assert state["watermarks"]["ethereum"]["max_block_number"] == 20_000_010
