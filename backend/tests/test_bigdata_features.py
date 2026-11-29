"""Tests for distributed Spark wallet behavioural feature extraction."""
from __future__ import annotations

import pytest

from src.bigdata.feature_extractor import (
    BEHAVIOURAL_FEATURE_COLUMNS,
    SparkFeatureExtractor,
)
from src.bigdata.hdfs_client import HDFSClient
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import TransactionProcessor


def test_spark_feature_extraction_exact_values(tmp_path):
    hdfs = HDFSClient(
        webhdfs_url="http://127.0.0.1:19999",
        local_fallback_dir=str(tmp_path / "bigdata_feat"),
        allow_local_fallback=True,
        timeout_seconds=1,
    )
    spark = get_spark_session()
    processor = TransactionProcessor(hdfs_client=hdfs, spark_session=spark)
    extractor = SparkFeatureExtractor(hdfs_client=hdfs, spark_session=spark)

    wallet_a = "0x" + "a" * 40
    wallet_b = "0x" + "b" * 40
    wallet_susp = "0x" + "f" * 40

    txs = [
        # wallet_a receives 10 ETH from wallet_b at 02:00 UTC (night)
        {
            "tx_hash": "0x" + "1" * 64,
            "network": "ethereum",
            "sender_address": wallet_b,
            "receiver_address": wallet_a,
            "amount": 10.0,
            "timestamp": "2026-10-01T02:00:00Z",
            "fee": 0.002,
            "block_number": 100,
        },
        # wallet_a sends 4 ETH to wallet_susp at 03:00 UTC (3600s later, night)
        {
            "tx_hash": "0x" + "2" * 64,
            "network": "ethereum",
            "sender_address": wallet_a,
            "receiver_address": wallet_susp,
            "amount": 4.0,
            "timestamp": "2026-10-01T03:00:00Z",
            "fee": 0.004,
            "block_number": 110,
        },
        # wallet_a sends 1 ETH to wallet_b at 15:00 UTC (43200s later, daytime)
        {
            "tx_hash": "0x" + "3" * 64,
            "network": "ethereum",
            "sender_address": wallet_a,
            "receiver_address": wallet_b,
            "amount": 1.0,
            "timestamp": "2026-10-01T15:00:00Z",
            "fee": 0.003,
            "block_number": 120,
        },
    ]

    processor.ingest_transactions(txs)
    summary = extractor.run_and_persist(
        network="ethereum",
        suspicious_addresses=[wallet_susp],
        processor=processor,
    )
    assert summary["transactions_processed"] == 3
    assert summary["wallets_extracted"] == 3

    fa = extractor.get_wallet_features(wallet_a, network="ethereum")
    assert fa is not None
    for col in BEHAVIOURAL_FEATURE_COLUMNS:
        assert col in fa

    assert fa["total_incoming_tx"] == 1
    assert fa["total_outgoing_tx"] == 2
    assert fa["total_tx_count"] == 3
    assert fa["total_incoming_volume"] == pytest.approx(10.0)
    assert fa["total_outgoing_volume"] == pytest.approx(5.0)
    assert fa["total_volume"] == pytest.approx(15.0)
    assert fa["avg_tx_amount"] == pytest.approx(5.0)
    assert fa["max_tx_amount"] == pytest.approx(10.0)
    assert fa["unique_counterparties"] == 2
    assert fa["incoming_to_outgoing_volume_ratio"] == pytest.approx(2.0)
    # Inter-tx gaps: 3600s and 43200s -> average 23400s
    assert fa["avg_time_between_tx_sec"] == pytest.approx(23400.0)
    # 2 of 3 txs occurred in hours < 6 UTC
    assert fa["night_tx_ratio"] == pytest.approx(2.0 / 3.0, rel=1e-3)
    # 3 distinct hours -> Shannon entropy = log2(3) ~= 1.58496
    assert fa["activity_hour_entropy"] == pytest.approx(1.58496, rel=1e-3)
    # 1 tx with known suspicious address wallet_susp
    assert fa["suspicious_interaction_count"] == 1
    assert fa["suspicious_interaction_ratio"] == pytest.approx(1.0 / 3.0, rel=1e-3)
