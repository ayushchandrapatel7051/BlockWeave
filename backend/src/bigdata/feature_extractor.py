"""
Distributed wallet-level behavioural feature extraction using Apache Spark.

Computes per-wallet statistics using distributed Spark SQL aggregations and
window functions — never collecting raw transactions into driver memory.
"""
from __future__ import annotations

import time
from typing import Any, Dict, Iterable, List, Optional

from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import TransactionProcessor
from src.utils.logger import logger

WALLET_FEATURES_PARQUET_PATH = "processed/wallet_features_parquet"

# Ordered canonical list of numeric ML features extracted per wallet.
BEHAVIOURAL_FEATURE_COLUMNS: List[str] = [
    "total_incoming_tx",
    "total_outgoing_tx",
    "total_tx_count",
    "total_incoming_volume",
    "total_outgoing_volume",
    "total_volume",
    "avg_tx_amount",
    "max_tx_amount",
    "std_tx_amount",
    "unique_counterparties",
    "tx_frequency_per_day",
    "incoming_to_outgoing_volume_ratio",
    "avg_time_between_tx_sec",
    "activity_hour_entropy",
    "night_tx_ratio",
    "avg_fee",
    "suspicious_interaction_count",
    "suspicious_interaction_ratio",
    "active_span_days",
]


class SparkFeatureExtractor:
    """Extracts wallet-level behavioural features via distributed PySpark jobs."""

    def __init__(
        self,
        hdfs_client: Optional[HDFSClient] = None,
        spark_session=None,
    ):
        self.hdfs = hdfs_client or get_hdfs_client()
        self._spark = spark_session

    @property
    def spark(self):
        if self._spark is None:
            self._spark = get_spark_session()
        return self._spark

    def extract_features_df(
        self,
        transactions_df,
        suspicious_addresses: Optional[Iterable[str]] = None,
    ):
        """Transform a standardized transactions Spark DataFrame into wallet features.

        Each transaction `(sender -> receiver)` produces two wallet-event rows
        (one outgoing event for sender, one incoming event for receiver), then
        aggregations and window functions run in parallel across Spark partitions.
        """
        from pyspark.sql import Window, functions as F

        suspicious_set = sorted(
            {addr.strip().lower() for addr in (suspicious_addresses or []) if addr}
        )

        outgoing = transactions_df.select(
            F.col("network"),
            F.col("sender_address").alias("wallet_address"),
            F.col("receiver_address").alias("counterparty"),
            F.lit("out").alias("direction"),
            F.col("amount").cast("double").alias("amount"),
            F.col("fee").cast("double").alias("fee"),
            F.col("timestamp").alias("timestamp"),
        )
        incoming = transactions_df.select(
            F.col("network"),
            F.col("receiver_address").alias("wallet_address"),
            F.col("sender_address").alias("counterparty"),
            F.lit("in").alias("direction"),
            F.col("amount").cast("double").alias("amount"),
            F.col("fee").cast("double").alias("fee"),
            F.col("timestamp").alias("timestamp"),
        )

        events = outgoing.unionByName(incoming).withColumn(
            "ts_epoch", F.unix_timestamp(F.col("timestamp")).cast("double")
        ).withColumn(
            "tx_hour", F.hour(F.col("timestamp"))
        )

        if suspicious_set:
            susp_df = self.spark.createDataFrame(
                [(a,) for a in suspicious_set], ["suspicious_addr"]
            )
            events = (
                events.withColumn("_cp_lower", F.lower(F.col("counterparty")))
                .join(
                    F.broadcast(susp_df),
                    F.col("_cp_lower") == F.col("suspicious_addr"),
                    how="left",
                )
                .withColumn(
                    "is_suspicious_cp",
                    F.when(F.col("suspicious_addr").isNotNull(), F.lit(1)).otherwise(F.lit(0)),
                )
                .drop("_cp_lower", "suspicious_addr")
            )
        else:
            events = events.withColumn("is_suspicious_cp", F.lit(0))

        # Inter-transaction interval via distributed Spark Window function
        time_win = Window.partitionBy("network", "wallet_address").orderBy("ts_epoch")
        events_with_gap = events.withColumn(
            "prev_ts_epoch", F.lag("ts_epoch").over(time_win)
        ).withColumn(
            "inter_tx_sec",
            F.when(
                F.col("prev_ts_epoch").isNotNull(),
                F.greatest(F.lit(0.0), F.col("ts_epoch") - F.col("prev_ts_epoch")),
            ),
        )

        # Core wallet aggregations
        base_agg = events_with_gap.groupBy("network", "wallet_address").agg(
            F.sum(F.when(F.col("direction") == "in", 1).otherwise(0)).alias("total_incoming_tx"),
            F.sum(F.when(F.col("direction") == "out", 1).otherwise(0)).alias("total_outgoing_tx"),
            F.count("*").alias("total_tx_count"),
            F.sum(F.when(F.col("direction") == "in", F.col("amount")).otherwise(0.0)).alias(
                "total_incoming_volume"
            ),
            F.sum(F.when(F.col("direction") == "out", F.col("amount")).otherwise(0.0)).alias(
                "total_outgoing_volume"
            ),
            F.sum("amount").alias("total_volume"),
            F.avg("amount").alias("avg_tx_amount"),
            F.max("amount").alias("max_tx_amount"),
            F.coalesce(F.stddev_pop("amount"), F.lit(0.0)).alias("std_tx_amount"),
            F.countDistinct("counterparty").alias("unique_counterparties"),
            F.coalesce(F.avg("inter_tx_sec"), F.lit(0.0)).alias("avg_time_between_tx_sec"),
            F.avg(F.when(F.col("tx_hour") < 6, F.lit(1.0)).otherwise(F.lit(0.0))).alias(
                "night_tx_ratio"
            ),
            F.coalesce(F.avg("fee"), F.lit(0.0)).alias("avg_fee"),
            F.sum("is_suspicious_cp").alias("suspicious_interaction_count"),
            F.min("timestamp").alias("first_seen_ts"),
            F.max("timestamp").alias("last_seen_ts"),
            ((F.max("ts_epoch") - F.min("ts_epoch")) / F.lit(86400.0)).alias("active_span_days"),
        )

        # Hourly activity distribution Shannon entropy: -sum(p * log2(p))
        hourly_counts = events.groupBy("network", "wallet_address", "tx_hour").agg(
            F.count("*").alias("hour_tx_count")
        )
        wallet_totals = hourly_counts.groupBy("network", "wallet_address").agg(
            F.sum("hour_tx_count").alias("_total_h")
        )
        entropy_df = (
            hourly_counts.join(wallet_totals, on=["network", "wallet_address"], how="inner")
            .withColumn("p", F.col("hour_tx_count") / F.col("_total_h"))
            .withColumn("neg_p_log2_p", -F.col("p") * F.log2(F.col("p")))
            .groupBy("network", "wallet_address")
            .agg(F.coalesce(F.sum("neg_p_log2_p"), F.lit(0.0)).alias("activity_hour_entropy"))
        )

        # Join and derive ratio & frequency features
        features_df = (
            base_agg.join(entropy_df, on=["network", "wallet_address"], how="left")
            .withColumn(
                "activity_hour_entropy",
                F.coalesce(F.col("activity_hour_entropy"), F.lit(0.0)),
            )
            .withColumn(
                "tx_frequency_per_day",
                F.col("total_tx_count") / F.greatest(F.col("active_span_days"), F.lit(1.0 / 24.0)),
            )
            .withColumn(
                "incoming_to_outgoing_volume_ratio",
                F.when(
                    F.col("total_outgoing_volume") > 0.0,
                    F.least(
                        F.lit(1000.0),
                        F.col("total_incoming_volume") / F.col("total_outgoing_volume"),
                    ),
                ).otherwise(
                    F.when(F.col("total_incoming_volume") > 0.0, F.lit(1000.0)).otherwise(F.lit(0.0))
                ),
            )
            .withColumn(
                "suspicious_interaction_ratio",
                F.when(
                    F.col("total_tx_count") > 0,
                    F.col("suspicious_interaction_count") / F.col("total_tx_count"),
                ).otherwise(F.lit(0.0)),
            )
        )

        return features_df

    def run_and_persist(
        self,
        network: Optional[str] = None,
        suspicious_addresses: Optional[Iterable[str]] = None,
        processor: Optional[TransactionProcessor] = None,
    ) -> Dict[str, Any]:
        """Run distributed feature extraction on stored transactions and save Parquet."""
        started = time.perf_counter()
        tx_processor = processor or TransactionProcessor(
            hdfs_client=self.hdfs, spark_session=self.spark
        )
        tx_df = tx_processor.read_transactions_df(network=network)
        tx_count = tx_df.count()
        if tx_count == 0:
            return {
                "transactions_processed": 0,
                "wallets_extracted": 0,
                "duration_seconds": round(time.perf_counter() - started, 4),
                "parquet_path": self.hdfs.resolve_spark_path(WALLET_FEATURES_PARQUET_PATH),
            }

        features_df = self.extract_features_df(
            tx_df, suspicious_addresses=suspicious_addresses
        ).cache()
        try:
            wallet_count = features_df.count()
            out_uri = self.hdfs.resolve_spark_path(WALLET_FEATURES_PARQUET_PATH)
            (
                features_df.write.mode("overwrite")
                .partitionBy("network")
                .parquet(out_uri)
            )
        finally:
            features_df.unpersist()

        duration = round(time.perf_counter() - started, 4)
        logger.info(
            f"Extracted Spark behavioural features for {wallet_count} wallets "
            f"from {tx_count} transactions in {duration}s"
        )
        return {
            "transactions_processed": int(tx_count),
            "wallets_extracted": int(wallet_count),
            "duration_seconds": duration,
            "throughput_tx_per_sec": round(tx_count / max(duration, 1e-6), 2),
            "parquet_path": out_uri,
            "feature_columns": list(BEHAVIOURAL_FEATURE_COLUMNS),
        }

    def read_features_df(self, network: Optional[str] = None):
        """Read persisted wallet features Parquet DataFrame (or None if empty)."""
        if not self.hdfs.exists(WALLET_FEATURES_PARQUET_PATH):
            return None
        entries = self.hdfs.list_status(WALLET_FEATURES_PARQUET_PATH)
        if not entries:
            return None
        uri = self.hdfs.resolve_spark_path(WALLET_FEATURES_PARQUET_PATH)
        df = self.spark.read.parquet(uri)
        if network:
            from pyspark.sql import functions as F

            df = df.filter(F.col("network") == network.strip().lower())
        return df

    def get_wallet_features(
        self, wallet_address: str, network: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Lookup a single wallet's persisted Spark behavioural feature row."""
        df = self.read_features_df(network=network)
        if df is None:
            return None
        from pyspark.sql import functions as F

        target = wallet_address.strip()
        row = (
            df.filter(F.lower(F.col("wallet_address")) == target.lower())
            .limit(1)
            .collect()
        )
        if not row:
            return None
        rec = row[0].asDict(recursive=True)
        for ts_col in ("first_seen_ts", "last_seen_ts"):
            if rec.get(ts_col) is not None and hasattr(rec[ts_col], "isoformat"):
                rec[ts_col] = rec[ts_col].isoformat()
        return rec
