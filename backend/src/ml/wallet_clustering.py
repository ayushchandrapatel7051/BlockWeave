"""
Distributed behavioural wallet clustering using Apache Spark MLlib K-Means.

Groups wallets exhibiting similar on-chain behavioural patterns (volume,
frequency, counterparty fan-out, temporal entropy) and evaluates cluster
separation using Spark's `ClusteringEvaluator` (Silhouette score).

Important analytical boundary:
    Behavioural cluster membership reflects similar transaction patterns only.
    It MUST NEVER be interpreted as proof of common ownership or VASP control.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.bigdata.feature_extractor import BEHAVIOURAL_FEATURE_COLUMNS
from src.ml.model_registry import ModelRegistry
from src.ml.preprocessing import (
    build_spark_preprocessing_stages,
    sanitize_feature_dataframe,
    select_informative_columns,
)
from src.utils.logger import logger

OWNERSHIP_DISCLAIMER = (
    "Behavioural clustering groups wallets with similar transaction statistics. "
    "Cluster membership does NOT establish common ownership or shared entity control."
)


class SparkWalletClusterer:
    """Distributed K-Means behavioural wallet clustering using Spark MLlib."""

    ALGORITHM_NAME = "spark_mllib_kmeans"
    MODEL_TYPE = "wallet_clustering"

    def __init__(
        self,
        feature_columns: Optional[Sequence[str]] = None,
        k: int = 4,
        seed: int = 42,
        registry: Optional[ModelRegistry] = None,
    ):
        self.feature_columns = list(feature_columns or BEHAVIOURAL_FEATURE_COLUMNS)
        self.k = max(2, int(k))
        self.seed = int(seed)
        self.registry = registry or ModelRegistry()

        self.pipeline_model = None
        self.cluster_profiles: List[Dict[str, Any]] = []
        self.silhouette_score: Optional[float] = None
        self.version: Optional[str] = None

    def fit(self, features_df, register: bool = True) -> Dict[str, Any]:
        """Fit Spark MLlib K-Means and compute per-cluster behavioural summaries."""
        from pyspark.ml import Pipeline
        from pyspark.ml.clustering import KMeans
        from pyspark.ml.evaluation import ClusteringEvaluator
        from pyspark.sql import functions as F

        row_count = features_df.count()
        if row_count < 3:
            raise ValueError(
                f"Need at least 3 wallet rows to fit clustering model (got {row_count})."
            )

        effective_k = min(self.k, max(2, row_count // 2))
        self.feature_columns = select_informative_columns(features_df, self.feature_columns)
        prepared_df, proc_cols = sanitize_feature_dataframe(
            features_df, self.feature_columns, apply_log1p=True
        )

        stages = build_spark_preprocessing_stages(
            proc_cols, output_features_col="scaled_features"
        )
        kmeans = KMeans(
            featuresCol="scaled_features",
            predictionCol="cluster_id",
            k=effective_k,
            seed=self.seed,
            maxIter=30,
        )
        pipeline = Pipeline(stages=stages + [kmeans])
        self.pipeline_model = pipeline.fit(prepared_df)

        clustered = self.pipeline_model.transform(prepared_df).cache()
        try:
            distinct_clusters = clustered.select("cluster_id").distinct().count()
            if distinct_clusters >= 2:
                evaluator = ClusteringEvaluator(
                    featuresCol="scaled_features",
                    predictionCol="cluster_id",
                    metricName="silhouette",
                    distanceMeasure="squaredEuclidean",
                )
                self.silhouette_score = round(float(evaluator.evaluate(clustered)), 4)
            else:
                self.silhouette_score = None

            summary_rows = (
                clustered.groupBy("cluster_id")
                .agg(
                    F.count("*").alias("wallet_count"),
                    F.coalesce(F.avg("total_tx_count"), F.lit(0.0)).alias("avg_tx_count"),
                    F.coalesce(F.avg("total_volume"), F.lit(0.0)).alias("avg_volume"),
                    F.coalesce(F.avg("unique_counterparties"), F.lit(0.0)).alias(
                        "avg_counterparties"
                    ),
                    F.coalesce(F.avg("tx_frequency_per_day"), F.lit(0.0)).alias(
                        "avg_tx_frequency_per_day"
                    ),
                    F.coalesce(F.avg("suspicious_interaction_ratio"), F.lit(0.0)).alias(
                        "avg_suspicious_ratio"
                    ),
                )
                .orderBy("cluster_id")
                .collect()
            )
        finally:
            clustered.unpersist()

        self.cluster_profiles = []
        for r in summary_rows:
            cid = int(r["cluster_id"])
            avg_tx = float(r["avg_tx_count"])
            avg_vol = float(r["avg_volume"])
            avg_cp = float(r["avg_counterparties"])
            avg_susp = float(r["avg_suspicious_ratio"])
            label = self._name_cluster_profile(avg_tx, avg_vol, avg_cp, avg_susp)
            self.cluster_profiles.append(
                {
                    "cluster_id": cid,
                    "label": label,
                    "wallet_count": int(r["wallet_count"]),
                    "avg_tx_count": round(avg_tx, 2),
                    "avg_volume": round(avg_vol, 4),
                    "avg_counterparties": round(avg_cp, 2),
                    "avg_tx_frequency_per_day": round(float(r["avg_tx_frequency_per_day"]), 4),
                    "avg_suspicious_ratio": round(avg_susp, 4),
                }
            )

        report = {
            "algorithm": self.ALGORITHM_NAME,
            "k": effective_k,
            "wallets_clustered": int(row_count),
            "silhouette_score": self.silhouette_score,
            "clusters": self.cluster_profiles,
            "disclaimer": OWNERSHIP_DISCLAIMER,
        }

        if register:
            reg = self.registry.register_spark_model(
                model_type=self.MODEL_TYPE,
                pipeline_model=self.pipeline_model,
                algorithm=self.ALGORITHM_NAME,
                feature_columns=self.feature_columns,
                metrics={
                    "k": effective_k,
                    "silhouette_score": self.silhouette_score,
                    "wallets_clustered": int(row_count),
                },
                extra_metadata=report,
            )
            self.version = reg["version"]
            report["version"] = self.version

        logger.info(
            f"Fitted Spark K-Means wallet clusterer (k={effective_k}, "
            f"silhouette={self.silhouette_score}, wallets={row_count})"
        )
        return report

    @staticmethod
    def _name_cluster_profile(
        avg_tx: float, avg_vol: float, avg_cp: float, avg_susp: float
    ) -> str:
        if avg_susp >= 0.15:
            return "Elevated Suspicious-Counterparty Exposure Pattern"
        if avg_tx >= 100 and avg_cp >= 30:
            return "High-Throughput Hub / Aggregator Pattern"
        if avg_vol >= 500:
            return "High-Value Transfer Pattern"
        if avg_tx >= 20:
            return "Active Multi-Counterparty Pattern"
        return "Low-Frequency Standard Activity Pattern"

    def transform_df(self, features_df):
        if self.pipeline_model is None:
            raise RuntimeError("Wallet clusterer is not fitted or loaded.")
        prepared_df, _ = sanitize_feature_dataframe(
            features_df, self.feature_columns, apply_log1p=True
        )
        return self.pipeline_model.transform(prepared_df)

    def get_cluster_label(self, cluster_id: int) -> str:
        for prof in self.cluster_profiles:
            if prof["cluster_id"] == int(cluster_id):
                return prof["label"]
        return f"Behavioural Cluster #{cluster_id}"

    def load_latest(self) -> bool:
        model, entry = self.registry.load_spark_model(self.MODEL_TYPE)
        if model is None or entry is None:
            return False
        extra = entry.get("extra_metadata") or {}
        self.pipeline_model = model
        self.feature_columns = list(entry.get("feature_columns") or self.feature_columns)
        self.cluster_profiles = list(extra.get("clusters") or [])
        self.silhouette_score = extra.get("silhouette_score")
        self.version = entry.get("version")
        return True
