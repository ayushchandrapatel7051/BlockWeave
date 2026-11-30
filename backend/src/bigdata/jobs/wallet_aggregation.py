"""
Spark Job: Distributed wallet aggregation and behavioural feature extraction.

Aggregates raw HDFS Parquet transactions by wallet address, incorporates known
sanctioned/suspicious addresses from PostgreSQL (when available) or explicit
overrides, and writes wallet feature Parquet partitions for downstream ML.
"""
from __future__ import annotations

from datetime import datetime, timezone
from src.utils.time_utils import utc_iso_now
from typing import Any, Dict, Iterable, List, Optional

from src.bigdata.feature_extractor import (
    WALLET_FEATURES_PARQUET_PATH,
    SparkFeatureExtractor,
)
from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import TransactionProcessor
from src.utils.logger import logger

WALLET_AGGREGATION_REPORT_PATH = "processed/analytics/wallet_aggregation_latest.json"


def _load_sanctioned_addresses_from_db(db=None) -> List[str]:
    """Best-effort lookup of known sanctioned addresses from PostgreSQL."""
    if db is None:
        return []
    try:
        from src.models import SanctionedAddress

        rows = db.query(SanctionedAddress.address).all()
        return [r[0].lower() for r in rows if r and r[0]]
    except Exception as exc:
        logger.warning(f"Could not load sanctioned addresses from DB: {exc}")
        return []


def run_wallet_aggregation_job(
    network: Optional[str] = None,
    suspicious_addresses: Optional[Iterable[str]] = None,
    db=None,
    hdfs_client: Optional[HDFSClient] = None,
    spark_session=None,
) -> Dict[str, Any]:
    """Execute distributed wallet aggregation and persist wallet behavioural features."""
    hdfs = hdfs_client or get_hdfs_client()
    spark = spark_session or get_spark_session()
    processor = TransactionProcessor(hdfs_client=hdfs, spark_session=spark)
    extractor = SparkFeatureExtractor(hdfs_client=hdfs, spark_session=spark)

    known_suspicious = set(a.lower() for a in (suspicious_addresses or []) if a)
    known_suspicious.update(_load_sanctioned_addresses_from_db(db))

    result = extractor.run_and_persist(
        network=network,
        suspicious_addresses=known_suspicious,
        processor=processor,
    )
    storage_stats = hdfs.get_directory_stats(WALLET_FEATURES_PARQUET_PATH)
    report = {
        "generated_at": utc_iso_now(),
        "network_filter": network,
        "known_suspicious_addresses_checked": len(known_suspicious),
        "feature_dataset_bytes": storage_stats.total_bytes,
        "storage_backend": storage_stats.storage_backend,
        "hdfs_connected": storage_stats.hdfs_connected,
        **result,
    }
    hdfs.write_json(WALLET_AGGREGATION_REPORT_PATH, report, overwrite=True)
    return report
