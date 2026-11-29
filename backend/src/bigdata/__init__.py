"""
Big Data processing layer using Hadoop HDFS and Apache Spark (PySpark).

Modules:
    hdfs_client: WebHDFS client with explicit local-filesystem fallback.
    spark_session: Managed SparkSession lifecycle and cluster health reporting.
    transaction_processor: Standardized schema validation, incremental Parquet ingestion,
        and distributed Spark transaction analytics.
    feature_extractor: Distributed wallet-level behavioural feature engineering.
    jobs: Runnable Spark analytics and wallet aggregation jobs.
"""
from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import SparkSessionManager, get_spark_session, get_spark_status

__all__ = [
    "HDFSClient",
    "get_hdfs_client",
    "SparkSessionManager",
    "get_spark_session",
    "get_spark_status",
]
