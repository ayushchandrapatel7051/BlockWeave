"""
Unified ML inference service for cryptocurrency wallet intelligence.

Loads registered Spark MLlib models (anomaly detector, supervised wallet
classifier, and behavioural K-Means clusterer) to score either:
  - Bulk wallet feature Parquet tables (distributed Spark DataFrame transform),
    persisted to `processed/wallet_predictions_parquet`.
  - Individual wallets on-demand from stored features or live transactions.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from src.utils.time_utils import utc_iso_now
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from src.bigdata.feature_extractor import (
    BEHAVIOURAL_FEATURE_COLUMNS,
    SparkFeatureExtractor,
)
from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import (
    TransactionProcessor,
    get_transaction_spark_schema,
    standardize_transaction_record,
)
from src.ml.anomaly_detection import SparkAnomalyDetector
from src.ml.model_evaluation import EVALUATION_REPORT_HDFS_PATH
from src.ml.model_registry import ModelRegistry
from src.ml.wallet_classifier import SparkWalletClassifier
from src.ml.wallet_clustering import OWNERSHIP_DISCLAIMER, SparkWalletClusterer
from src.utils.config import settings
from src.utils.logger import logger

WALLET_PREDICTIONS_PARQUET_PATH = "processed/wallet_predictions_parquet"


class WalletMLPredictionService:
    """Serves Spark MLlib anomaly, classification, and clustering predictions."""

    def __init__(
        self,
        hdfs_client: Optional[HDFSClient] = None,
        spark_session=None,
        registry: Optional[ModelRegistry] = None,
    ):
        self.hdfs = hdfs_client or get_hdfs_client()
        self._spark = spark_session
        self.registry = registry or ModelRegistry(hdfs_client=self.hdfs)

        self.anomaly_detector = SparkAnomalyDetector(registry=self.registry)
        self.classifier = SparkWalletClassifier(registry=self.registry)
        self.clusterer = SparkWalletClusterer(registry=self.registry)
        self._loaded = False

    @property
    def spark(self):
        if self._spark is None:
            self._spark = get_spark_session()
        return self._spark

    def ensure_models_loaded(self) -> Dict[str, bool]:
        """Attempt to load latest registered Spark MLlib models."""
        anomaly_ok = (
            self.anomaly_detector.pipeline_model is not None
            or self.anomaly_detector.load_latest()
        )
        classifier_ok = (
            self.classifier.pipeline_model is not None
            or self.classifier.load_latest()
        )
        cluster_ok = (
            self.clusterer.pipeline_model is not None
            or self.clusterer.load_latest()
        )
        self._loaded = True
        return {
            "anomaly_detector": anomaly_ok,
            "wallet_classifier": classifier_ok,
            "wallet_clusterer": cluster_ok,
        }

    def score_features_df(self, features_df):
        """Apply all available Spark MLlib models to a wallet features DataFrame."""
        from pyspark.sql import functions as F

        status = self.ensure_models_loaded()
        df = features_df

        if status["anomaly_detector"]:
            scored = self.anomaly_detector.score_df(df)
            keep_cols = list(df.columns) + [
                "centroid_distance",
                "anomaly_score",
                "is_anomalous",
            ]
            df = scored.select(*[c for c in keep_cols if c in scored.columns])
        else:
            df = (
                df.withColumn("centroid_distance", F.lit(None).cast("double"))
                .withColumn("anomaly_score", F.lit(None).cast("double"))
                .withColumn("is_anomalous", F.lit(None).cast("boolean"))
            )

        if status["wallet_classifier"]:
            clf = self.classifier.predict_df(df)
            keep_cols = list(df.columns) + [
                "risk_probability",
                "predicted_category",
            ]
            df = clf.select(*[c for c in keep_cols if c in clf.columns])
        else:
            df = df.withColumn("risk_probability", F.lit(None).cast("double")).withColumn(
                "predicted_category", F.lit(None).cast("string")
            )

        if status["wallet_clusterer"]:
            cl = self.clusterer.transform_df(df)
            keep_cols = list(df.columns) + ["cluster_id"]
            df = cl.select(*[c for c in keep_cols if c in cl.columns])
        else:
            df = df.withColumn("cluster_id", F.lit(None).cast("int"))

        return df

    def run_batch_scoring(self, network: Optional[str] = None) -> Dict[str, Any]:
        """Score all persisted wallet features in Spark and save Parquet predictions."""
        started = time.perf_counter()
        extractor = SparkFeatureExtractor(hdfs_client=self.hdfs, spark_session=self.spark)
        features_df = extractor.read_features_df(network=network)
        if features_df is None:
            return {
                "wallets_scored": 0,
                "anomalous_wallets": 0,
                "models_loaded": self.ensure_models_loaded(),
                "duration_seconds": round(time.perf_counter() - started, 4),
            }

        scored_df = self.score_features_df(features_df).cache()
        try:
            from pyspark.sql import functions as F

            total = scored_df.count()
            anomalous = (
                scored_df.filter(F.col("is_anomalous") == True).count()  # noqa: E712
                if "is_anomalous" in scored_df.columns
                else 0
            )
            category_rows = (
                scored_df.groupBy("predicted_category").count().collect()
                if "predicted_category" in scored_df.columns
                else []
            )
            out_uri = self.hdfs.resolve_spark_path(WALLET_PREDICTIONS_PARQUET_PATH)
            scored_df.write.mode("overwrite").partitionBy("network").parquet(out_uri)
        finally:
            scored_df.unpersist()

        duration = round(time.perf_counter() - started, 4)
        return {
            "wallets_scored": int(total),
            "anomalous_wallets": int(anomalous),
            "category_breakdown": {
                str(r["predicted_category"] or "unclassified"): int(r["count"])
                for r in category_rows
            },
            "models_loaded": self.ensure_models_loaded(),
            "parquet_path": out_uri,
            "duration_seconds": duration,
        }

    def predict_wallet(
        self,
        wallet_address: str,
        network: str = "ethereum",
        transactions: Optional[Sequence[Any]] = None,
        suspicious_addresses: Optional[Sequence[str]] = None,
        ingest_to_hdfs: bool = True,
    ) -> Dict[str, Any]:
        """Compute full Big Data & Spark ML intelligence for a single wallet.

        If `transactions` are supplied (e.g. from the existing VASP attribution
        workflow), they are ingested into HDFS Parquet (optional) and processed
        through Spark feature extraction before Spark MLlib scoring. Otherwise
        previously persisted Parquet features/predictions are queried.
        """
        started = time.perf_counter()
        models_status = self.ensure_models_loaded()
        target_lower = wallet_address.strip().lower()
        net = network.strip().lower()

        feature_row: Optional[Dict[str, Any]] = None
        scored_row: Optional[Dict[str, Any]] = None
        source = "persisted_parquet"

        if transactions:
            std_rows = []
            for tx in transactions:
                rec, err = standardize_transaction_record(tx, default_network=net)
                if err is None and rec is not None:
                    std_rows.append(rec)

            if std_rows:
                source = "spark_live_extraction"
                if ingest_to_hdfs:
                    try:
                        proc = TransactionProcessor(
                            hdfs_client=self.hdfs, spark_session=self.spark
                        )
                        proc.ingest_transactions(
                            std_rows,
                            default_network=net,
                            source_label=f"attribution_pipeline:{net}:{target_lower}",
                            archive_raw_batch=False,
                        )
                    except Exception as exc:
                        logger.warning(f"Non-fatal HDFS ingestion during wallet prediction: {exc}")

                tx_df = self.spark.createDataFrame(
                    std_rows, schema=get_transaction_spark_schema()
                )
                extractor = SparkFeatureExtractor(
                    hdfs_client=self.hdfs, spark_session=self.spark
                )
                all_feat_df = extractor.extract_features_df(
                    tx_df, suspicious_addresses=suspicious_addresses
                )
                from pyspark.sql import functions as F

                target_feat_df = all_feat_df.filter(
                    F.lower(F.col("wallet_address")) == target_lower
                )
                scored_df = self.score_features_df(target_feat_df)
                rows = scored_df.limit(1).collect()
                if rows:
                    scored_row = rows[0].asDict(recursive=True)
                    feature_row = {
                        c: scored_row.get(c)
                        for c in BEHAVIOURAL_FEATURE_COLUMNS
                        if c in scored_row
                    }

        if scored_row is None:
            # Look up persisted prediction Parquet first, then persisted feature Parquet
            scored_row = self._lookup_persisted_prediction(target_lower, net)
            if scored_row is None:
                extractor = SparkFeatureExtractor(
                    hdfs_client=self.hdfs, spark_session=self.spark
                )
                feat_df = extractor.read_features_df(network=net)
                if feat_df is not None:
                    from pyspark.sql import functions as F

                    target_df = feat_df.filter(
                        F.lower(F.col("wallet_address")) == target_lower
                    )
                    if target_df.limit(1).count() > 0:
                        rows = self.score_features_df(target_df).limit(1).collect()
                        if rows:
                            scored_row = rows[0].asDict(recursive=True)

            if scored_row is not None:
                feature_row = {
                    c: scored_row.get(c)
                    for c in BEHAVIOURAL_FEATURE_COLUMNS
                    if c in scored_row
                }

        if scored_row is None:
            return {
                "available": False,
                "wallet_address": wallet_address,
                "network": net,
                "source": "not_found",
                "models_loaded": models_status,
                "message": (
                    "No transactions or extracted Spark features available for this wallet yet. "
                    "Ingest transactions or run wallet analysis first."
                ),
                "duration_seconds": round(time.perf_counter() - started, 4),
            }

        patterns = (
            self.anomaly_detector.explain_wallet_row(feature_row or scored_row)
            if models_status["anomaly_detector"]
            else []
        )
        cluster_id = scored_row.get("cluster_id")
        cluster_label = (
            self.clusterer.get_cluster_label(int(cluster_id))
            if cluster_id is not None
            else None
        )

        # Clean serialization of timestamps
        clean_features = {}
        for k, v in (feature_row or {}).items():
            if hasattr(v, "isoformat"):
                clean_features[k] = v.isoformat()
            elif isinstance(v, float):
                clean_features[k] = round(v, 6)
            else:
                clean_features[k] = v

        return {
            "available": True,
            "wallet_address": wallet_address,
            "network": net,
            "source": source,
            "anomaly_detection": {
                "anomaly_score": (
                    round(float(scored_row["anomaly_score"]), 2)
                    if scored_row.get("anomaly_score") is not None
                    else None
                ),
                "is_anomalous": (
                    bool(scored_row["is_anomalous"])
                    if scored_row.get("is_anomalous") is not None
                    else None
                ),
                "centroid_distance": (
                    round(float(scored_row["centroid_distance"]), 4)
                    if scored_row.get("centroid_distance") is not None
                    else None
                ),
                "algorithm": self.anomaly_detector.ALGORITHM_NAME,
                "model_version": self.anomaly_detector.version,
                "suspicious_patterns": patterns,
            },
            "classification": {
                "predicted_category": scored_row.get("predicted_category"),
                "risk_probability": (
                    round(float(scored_row["risk_probability"]), 4)
                    if scored_row.get("risk_probability") is not None
                    else None
                ),
                "algorithm": self.classifier.algorithm,
                "model_version": self.classifier.version,
            },
            "clustering": {
                "cluster_id": int(cluster_id) if cluster_id is not None else None,
                "cluster_label": cluster_label,
                "algorithm": self.clusterer.ALGORITHM_NAME,
                "model_version": self.clusterer.version,
                "disclaimer": OWNERSHIP_DISCLAIMER,
            },
            "behavioural_features": clean_features,
            "models_loaded": models_status,
            "evaluated_at": utc_iso_now(),
            "duration_seconds": round(time.perf_counter() - started, 4),
        }

    def _lookup_persisted_prediction(
        self, wallet_lower: str, network: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        if not self.hdfs.exists(WALLET_PREDICTIONS_PARQUET_PATH):
            return None
        if not self.hdfs.list_status(WALLET_PREDICTIONS_PARQUET_PATH):
            return None
        from pyspark.sql import functions as F

        uri = self.hdfs.resolve_spark_path(WALLET_PREDICTIONS_PARQUET_PATH)
        df = self.spark.read.parquet(uri)
        if network:
            df = df.filter(F.col("network") == network.lower())
        rows = (
            df.filter(F.lower(F.col("wallet_address")) == wallet_lower)
            .limit(1)
            .collect()
        )
        return rows[0].asDict(recursive=True) if rows else None

    def list_anomalies(
        self,
        network: Optional[str] = None,
        only_anomalous: bool = False,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Query top anomalous wallets from persisted predictions Parquet."""
        if not self.hdfs.exists(WALLET_PREDICTIONS_PARQUET_PATH):
            return []
        if not self.hdfs.list_status(WALLET_PREDICTIONS_PARQUET_PATH):
            return []
        from pyspark.sql import functions as F

        self.ensure_models_loaded()
        uri = self.hdfs.resolve_spark_path(WALLET_PREDICTIONS_PARQUET_PATH)
        df = self.spark.read.parquet(uri)
        if network:
            df = df.filter(F.col("network") == network.lower())
        if only_anomalous and "is_anomalous" in df.columns:
            df = df.filter(F.col("is_anomalous") == True)  # noqa: E712
        rows = (
            df.orderBy(F.desc("anomaly_score"))
            .limit(max(1, min(limit, 500)))
            .collect()
        )
        results = []
        for r in rows:
            d = r.asDict(recursive=True)
            results.append(
                {
                    "wallet_address": d.get("wallet_address"),
                    "network": d.get("network"),
                    "anomaly_score": d.get("anomaly_score"),
                    "is_anomalous": d.get("is_anomalous"),
                    "centroid_distance": (
                        round(float(d["centroid_distance"]), 4)
                        if d.get("centroid_distance") is not None
                        else None
                    ),
                    "predicted_category": d.get("predicted_category"),
                    "risk_probability": d.get("risk_probability"),
                    "cluster_id": d.get("cluster_id"),
                    "total_tx_count": d.get("total_tx_count"),
                    "total_volume": (
                        round(float(d["total_volume"]), 6)
                        if d.get("total_volume") is not None
                        else 0.0
                    ),
                    "unique_counterparties": d.get("unique_counterparties"),
                    "suspicious_patterns": self.anomaly_detector.explain_wallet_row(d),
                }
            )
        return results

    def list_classifications(
        self,
        network: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Query wallet classifications from persisted predictions Parquet."""
        if not self.hdfs.exists(WALLET_PREDICTIONS_PARQUET_PATH):
            return []
        if not self.hdfs.list_status(WALLET_PREDICTIONS_PARQUET_PATH):
            return []
        from pyspark.sql import functions as F

        uri = self.hdfs.resolve_spark_path(WALLET_PREDICTIONS_PARQUET_PATH)
        df = self.spark.read.parquet(uri)
        if network:
            df = df.filter(F.col("network") == network.lower())
        if category:
            df = df.filter(F.lower(F.col("predicted_category")) == category.strip().lower())
        rows = (
            df.orderBy(F.desc("risk_probability"))
            .limit(max(1, min(limit, 500)))
            .collect()
        )
        return [
            {
                "wallet_address": r["wallet_address"],
                "network": r["network"],
                "predicted_category": r["predicted_category"],
                "risk_probability": r["risk_probability"],
                "anomaly_score": r["anomaly_score"],
                "cluster_id": r["cluster_id"],
                "total_tx_count": r["total_tx_count"],
                "total_volume": round(float(r["total_volume"] or 0.0), 6),
                "unique_counterparties": r["unique_counterparties"],
            }
            for r in rows
        ]

    def get_clusters_summary(self, network: Optional[str] = None) -> Dict[str, Any]:
        """Return cluster profiles and member counts (with non-ownership disclaimer)."""
        self.ensure_models_loaded()
        clusters_meta = self.registry.get_latest_metadata(SparkWalletClusterer.MODEL_TYPE)
        sample_members: Dict[int, List[str]] = {}

        if self.hdfs.exists(WALLET_PREDICTIONS_PARQUET_PATH) and self.hdfs.list_status(
            WALLET_PREDICTIONS_PARQUET_PATH
        ):
            from pyspark.sql import functions as F

            uri = self.hdfs.resolve_spark_path(WALLET_PREDICTIONS_PARQUET_PATH)
            df = self.spark.read.parquet(uri)
            if network:
                df = df.filter(F.col("network") == network.lower())
            if "cluster_id" in df.columns:
                rows = (
                    df.select("cluster_id", "wallet_address", "anomaly_score")
                    .orderBy(F.desc("anomaly_score"))
                    .limit(200)
                    .collect()
                )
                for r in rows:
                    cid = r["cluster_id"]
                    if cid is None:
                        continue
                    bucket = sample_members.setdefault(int(cid), [])
                    if len(bucket) < 8:
                        bucket.append(r["wallet_address"])

        profiles = []
        if clusters_meta:
            for prof in (clusters_meta.get("extra_metadata") or {}).get("clusters") or []:
                cid = int(prof["cluster_id"])
                profiles.append(
                    {
                        **prof,
                        "sample_wallets": sample_members.get(cid, []),
                    }
                )

        return {
            "available": bool(clusters_meta),
            "algorithm": SparkWalletClusterer.ALGORITHM_NAME,
            "model_version": clusters_meta.get("version") if clusters_meta else None,
            "silhouette_score": (
                (clusters_meta.get("extra_metadata") or {}).get("silhouette_score")
                if clusters_meta
                else None
            ),
            "clusters": profiles,
            "disclaimer": OWNERSHIP_DISCLAIMER,
        }

    def get_latest_evaluation_report(self) -> Optional[Dict[str, Any]]:
        """Load the latest persisted ML evaluation + benchmark report."""
        if self.hdfs.exists(EVALUATION_REPORT_HDFS_PATH):
            try:
                return self.hdfs.read_json(EVALUATION_REPORT_HDFS_PATH)
            except Exception as exc:
                logger.warning(f"Failed reading HDFS evaluation report: {exc}")
        local_file = Path(settings.BIGDATA_REPORTS_DIR).resolve() / "latest_evaluation.json"
        if local_file.exists():
            try:
                return json.loads(local_file.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning(f"Failed reading local evaluation report: {exc}")
        return None
