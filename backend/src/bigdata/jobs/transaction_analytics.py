"""
Spark Job: Distributed blockchain transaction analytics.

Computes network-level volumes, active wallets, fee distributions, daily
activity trends, and dataset storage statistics directly from HDFS Parquet.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from src.utils.time_utils import utc_iso_now
from typing import Any, Dict, Optional

from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import (
    RAW_TRANSACTIONS_PARQUET_PATH,
    TransactionProcessor,
)
from src.utils.logger import logger

ANALYTICS_SUMMARY_PATH = "processed/analytics/latest_summary.json"


def run_transaction_analytics_job(
    network: Optional[str] = None,
    hdfs_client: Optional[HDFSClient] = None,
    spark_session=None,
) -> Dict[str, Any]:
    """Execute distributed transaction analytics using PySpark SQL."""
    from pyspark.sql import functions as F

    started = time.perf_counter()
    hdfs = hdfs_client or get_hdfs_client()
    spark = spark_session or get_spark_session()
    processor = TransactionProcessor(hdfs_client=hdfs, spark_session=spark)

    tx_df = processor.read_transactions_df(network=network).cache()
    try:
        total_tx = tx_df.count()
        if total_tx == 0:
            storage_stats = hdfs.get_directory_stats(RAW_TRANSACTIONS_PARQUET_PATH)
            summary = {
                "generated_at": utc_iso_now(),
                "network_filter": network,
                "total_transactions": 0,
                "unique_wallets": 0,
                "total_volume": 0.0,
                "total_fees": 0.0,
                "avg_transaction_amount": 0.0,
                "networks": [],
                "daily_series": [],
                "hourly_distribution": [],
                "dataset_bytes": storage_stats.total_bytes,
                "storage_backend": storage_stats.storage_backend,
                "hdfs_connected": storage_stats.hdfs_connected,
                "processing_duration_seconds": round(time.perf_counter() - started, 4),
                "throughput_tx_per_sec": 0.0,
            }
            hdfs.write_json(ANALYTICS_SUMMARY_PATH, summary, overwrite=True)
            return summary

        # Distinct wallet count across senders and receivers (distributed)
        wallets_df = (
            tx_df.select(F.col("sender_address").alias("addr"))
            .union(tx_df.select(F.col("receiver_address").alias("addr")))
            .distinct()
        )
        unique_wallets = wallets_df.count()

        overall = tx_df.agg(
            F.coalesce(F.sum("amount"), F.lit(0.0)).alias("total_volume"),
            F.coalesce(F.sum("fee"), F.lit(0.0)).alias("total_fees"),
            F.coalesce(F.avg("amount"), F.lit(0.0)).alias("avg_amount"),
            F.max("amount").alias("max_amount"),
            F.min("timestamp").alias("earliest_tx"),
            F.max("timestamp").alias("latest_tx"),
        ).collect()[0]

        network_rows = (
            tx_df.groupBy("network")
            .agg(
                F.count("*").alias("tx_count"),
                F.coalesce(F.sum("amount"), F.lit(0.0)).alias("total_volume"),
                F.coalesce(F.avg("amount"), F.lit(0.0)).alias("avg_amount"),
                F.coalesce(F.sum("fee"), F.lit(0.0)).alias("total_fees"),
                F.countDistinct("sender_address").alias("unique_senders"),
                F.countDistinct("receiver_address").alias("unique_receivers"),
            )
            .orderBy(F.desc("tx_count"))
            .collect()
        )

        daily_rows = (
            tx_df.withColumn("tx_date", F.to_date(F.col("timestamp")))
            .groupBy("tx_date")
            .agg(
                F.count("*").alias("tx_count"),
                F.coalesce(F.sum("amount"), F.lit(0.0)).alias("volume"),
            )
            .orderBy("tx_date")
            .limit(90)
            .collect()
        )

        hourly_rows = (
            tx_df.withColumn("hour_utc", F.hour(F.col("timestamp")))
            .groupBy("hour_utc")
            .agg(
                F.count("*").alias("tx_count"),
                F.coalesce(F.sum("amount"), F.lit(0.0)).alias("volume"),
            )
            .orderBy("hour_utc")
            .collect()
        )
    finally:
        tx_df.unpersist()

    duration = round(time.perf_counter() - started, 4)
    storage_stats = hdfs.get_directory_stats(RAW_TRANSACTIONS_PARQUET_PATH)
    ingestion_state = processor.get_ingestion_state()

    summary = {
        "generated_at": utc_iso_now(),
        "network_filter": network,
        "total_transactions": int(total_tx),
        "unique_wallets": int(unique_wallets),
        "total_volume": round(float(overall["total_volume"]), 6),
        "total_fees": round(float(overall["total_fees"]), 6),
        "avg_transaction_amount": round(float(overall["avg_amount"]), 6),
        "max_transaction_amount": round(float(overall["max_amount"] or 0.0), 6),
        "earliest_tx": (
            overall["earliest_tx"].isoformat() if overall["earliest_tx"] else None
        ),
        "latest_tx": overall["latest_tx"].isoformat() if overall["latest_tx"] else None,
        "networks": [
            {
                "network": r["network"],
                "tx_count": int(r["tx_count"]),
                "total_volume": round(float(r["total_volume"]), 6),
                "avg_amount": round(float(r["avg_amount"]), 6),
                "total_fees": round(float(r["total_fees"]), 6),
                "unique_senders": int(r["unique_senders"]),
                "unique_receivers": int(r["unique_receivers"]),
            }
            for r in network_rows
        ],
        "daily_series": [
            {
                "date": str(r["tx_date"]),
                "tx_count": int(r["tx_count"]),
                "volume": round(float(r["volume"]), 6),
            }
            for r in daily_rows
        ],
        "hourly_distribution": [
            {
                "hour_utc": int(r["hour_utc"]),
                "tx_count": int(r["tx_count"]),
                "volume": round(float(r["volume"]), 6),
            }
            for r in hourly_rows
        ],
        "dataset_bytes": storage_stats.total_bytes,
        "dataset_files": storage_stats.file_count,
        "storage_backend": storage_stats.storage_backend,
        "hdfs_connected": storage_stats.hdfs_connected,
        "processing_duration_seconds": duration,
        "throughput_tx_per_sec": round(total_tx / max(duration, 1e-6), 2),
        "ingestion_batches": ingestion_state.get("batches", [])[-20:],
    }

    hdfs.write_json(ANALYTICS_SUMMARY_PATH, summary, overwrite=True)
    logger.info(
        f"Transaction analytics job complete: {total_tx} tx across {unique_wallets} wallets in {duration}s"
    )
    return summary
