"""
Distributed cryptocurrency wallet anomaly detection using Apache Spark MLlib.

Algorithm documentation:
    Apache Spark MLlib 3.5 does not ship a native Isolation Forest estimator.
    Accordingly, this module implements:
      1. Primary distributed detector (`spark_kmeans_distance`):
         A pure PySpark MLlib Pipeline (`Imputer` -> `VectorAssembler` ->
         `StandardScaler` -> `KMeans`) that computes each wallet's Euclidean
         distance to its nearest behavioural cluster centroid in standardized
         feature space. Distances are mapped to a calibrated 0-100 anomaly
         score using the empirical distance distribution (`median` and `p90` /
         contamination quantile computed via distributed `approxQuantile`).
         Because every step is a Spark DataFrame transformation, scoring scales
         horizontally without collecting raw records to the driver.
      2. Optional comparative Isolation Forest evaluator (`sklearn_isolation_forest`):
         When explicitly invoked on bounded datasets for benchmarking or hybrid
         validation, scikit-learn `IsolationForest` is evaluated alongside the
         Spark distance detector so both approaches can be compared honestly.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.bigdata.feature_extractor import BEHAVIOURAL_FEATURE_COLUMNS
from src.ml.model_registry import ModelRegistry
from src.ml.preprocessing import (
    build_spark_preprocessing_stages,
    compute_population_stats,
    sanitize_feature_dataframe,
    select_informative_columns,
)
from src.utils.logger import logger


def _describe_suspicious_patterns(
    row: Dict[str, Any],
    population_stats: Dict[str, Dict[str, float]],
) -> List[str]:
    """Identify human-readable behavioural deviations using fitted population z-scores."""
    patterns: List[str] = []

    def _z(col: str) -> float:
        stat = population_stats.get(col)
        if not stat or stat["std"] <= 1e-9:
            return 0.0
        val = float(row.get(col) or 0.0)
        return (val - stat["mean"]) / stat["std"]

    if float(row.get("suspicious_interaction_count") or 0) > 0:
        cnt = int(row.get("suspicious_interaction_count") or 0)
        patterns.append(
            f"Direct interaction with {cnt} known suspicious/sanctioned counterparty transaction(s)"
        )
    if _z("tx_frequency_per_day") >= 2.0:
        patterns.append(
            f"Unusually high transaction velocity ({float(row.get('tx_frequency_per_day') or 0):.2f} tx/day)"
        )
    if _z("total_volume") >= 2.0 or _z("max_tx_amount") >= 2.5:
        patterns.append(
            f"Extreme transaction volume outlier (total={float(row.get('total_volume') or 0):.4f}, max={float(row.get('max_tx_amount') or 0):.4f})"
        )
    if _z("unique_counterparties") >= 2.0:
        patterns.append(
            f"Fan-in/fan-out burst across {int(row.get('unique_counterparties') or 0)} unique counterparties"
        )
    ratio = float(row.get("incoming_to_outgoing_volume_ratio") or 0.0)
    if ratio >= 10.0 or (0.0 < ratio <= 0.1 and float(row.get("total_outgoing_volume") or 0) > 0):
        patterns.append(f"Strongly asymmetric incoming/outgoing volume ratio ({ratio:.2f})")
    if float(row.get("night_tx_ratio") or 0.0) >= 0.65 and int(row.get("total_tx_count") or 0) >= 5:
        patterns.append(
            f"Concentrated off-hours activity ({float(row.get('night_tx_ratio') or 0) * 100:.0f}% between 00:00–06:00 UTC)"
        )
    if (
        int(row.get("total_tx_count") or 0) >= 10
        and float(row.get("avg_time_between_tx_sec") or 0.0) > 0
        and float(row.get("avg_time_between_tx_sec") or 0.0) < 120.0
    ):
        patterns.append(
            f"Rapid automated-style cadence (mean interval {float(row.get('avg_time_between_tx_sec')):.1f}s)"
        )
    return patterns


class SparkAnomalyDetector:
    """Distributed Spark MLlib K-Means distance-based wallet anomaly detector."""

    ALGORITHM_NAME = "spark_mllib_kmeans_distance"
    MODEL_TYPE = "anomaly_detection"

    def __init__(
        self,
        feature_columns: Optional[Sequence[str]] = None,
        k: int = 5,
        contamination: float = 0.10,
        seed: int = 42,
        registry: Optional[ModelRegistry] = None,
    ):
        self.feature_columns = list(feature_columns or BEHAVIOURAL_FEATURE_COLUMNS)
        self.k = max(2, int(k))
        self.contamination = min(0.45, max(0.01, float(contamination)))
        self.seed = int(seed)
        self.registry = registry or ModelRegistry()

        self.pipeline_model = None
        self.centers: List[List[float]] = []
        self.threshold_distance: float = 0.0
        self.median_distance: float = 1.0
        self.p95_distance: float = 2.0
        self.population_stats: Dict[str, Dict[str, float]] = {}
        self.version: Optional[str] = None

    def fit(self, features_df, register: bool = True) -> Dict[str, Any]:
        """Fit the distributed Spark MLlib K-Means anomaly model."""
        from pyspark.ml import Pipeline
        from pyspark.ml.clustering import KMeans
        from pyspark.sql import functions as F

        row_count = features_df.count()
        if row_count < 3:
            raise ValueError(
                f"Need at least 3 wallet rows to fit anomaly detector (got {row_count})."
            )

        effective_k = min(self.k, max(2, row_count // 2))
        self.feature_columns = select_informative_columns(features_df, self.feature_columns)
        prepared_df, proc_cols = sanitize_feature_dataframe(
            features_df, self.feature_columns, apply_log1p=True
        )
        self.population_stats = compute_population_stats(features_df, self.feature_columns)

        stages = build_spark_preprocessing_stages(
            proc_cols, output_features_col="scaled_features"
        )
        kmeans = KMeans(
            featuresCol="scaled_features",
            predictionCol="anomaly_cluster",
            k=effective_k,
            seed=self.seed,
            maxIter=30,
        )
        pipeline = Pipeline(stages=stages + [kmeans])
        self.pipeline_model = pipeline.fit(prepared_df)

        kmeans_model = self.pipeline_model.stages[-1]
        self.centers = [c.tolist() for c in kmeans_model.clusterCenters()]

        scored_df = self._attach_distance_column(self.pipeline_model.transform(prepared_df))

        # Calibrate distance quantiles distributedly
        quantiles = scored_df.approxQuantile(
            "centroid_distance",
            [0.5, 1.0 - self.contamination, 0.95, 0.99],
            0.01,
        )
        self.median_distance = float(quantiles[0]) if quantiles else 1.0
        self.threshold_distance = float(quantiles[1]) if len(quantiles) > 1 else 2.0
        self.p95_distance = max(
            float(quantiles[2]) if len(quantiles) > 2 else self.threshold_distance,
            self.median_distance + 1e-6,
        )
        p99_distance = float(quantiles[3]) if len(quantiles) > 3 else self.p95_distance

        anomalous_count = scored_df.filter(
            F.col("centroid_distance") >= F.lit(self.threshold_distance)
        ).count()

        metadata = {
            "algorithm": self.ALGORITHM_NAME,
            "algorithm_note": (
                "Spark MLlib 3.5 does not include a built-in Isolation Forest. "
                "Implemented distributed K-Means centroid-distance anomaly detection "
                "over standardized log-scaled wallet behavioural features."
            ),
            "k": effective_k,
            "contamination": self.contamination,
            "training_wallets": int(row_count),
            "anomalous_wallets_in_train": int(anomalous_count),
            "median_distance": round(self.median_distance, 6),
            "threshold_distance": round(self.threshold_distance, 6),
            "p95_distance": round(self.p95_distance, 6),
            "p99_distance": round(p99_distance, 6),
            "centers": self.centers,
            "population_stats": self.population_stats,
        }

        if register:
            reg = self.registry.register_spark_model(
                model_type=self.MODEL_TYPE,
                pipeline_model=self.pipeline_model,
                algorithm=self.ALGORITHM_NAME,
                feature_columns=self.feature_columns,
                metrics={
                    "training_wallets": int(row_count),
                    "anomalous_wallets_in_train": int(anomalous_count),
                    "threshold_distance": round(self.threshold_distance, 6),
                },
                extra_metadata=metadata,
            )
            self.version = reg["version"]
            metadata["version"] = self.version

        logger.info(
            f"Fitted Spark anomaly detector (k={effective_k}, wallets={row_count}, "
            f"threshold_dist={self.threshold_distance:.4f})"
        )
        return metadata

    def _attach_distance_column(self, transformed_df):
        """Compute Euclidean distance from each wallet's scaled vector to its assigned centroid."""
        from pyspark.sql import functions as F
        from pyspark.sql.types import DoubleType

        centers_bc = self.centers

        def _euclidean_dist(vec, cluster_idx) -> float:
            if vec is None or cluster_idx is None:
                return 0.0
            idx = int(cluster_idx)
            if idx < 0 or idx >= len(centers_bc):
                return 0.0
            center = centers_bc[idx]
            vals = vec.toArray()
            s = 0.0
            for a, b in zip(vals, center):
                d = float(a) - float(b)
                s += d * d
            return math.sqrt(s)

        dist_udf = F.udf(_euclidean_dist, DoubleType())
        return transformed_df.withColumn(
            "centroid_distance",
            dist_udf(F.col("scaled_features"), F.col("anomaly_cluster")),
        )

    def score_df(self, features_df):
        """Return a Spark DataFrame augmented with anomaly_score (0-100) and is_anomalous."""
        if self.pipeline_model is None:
            raise RuntimeError("Anomaly detector is not fitted or loaded.")

        from pyspark.sql import functions as F

        prepared_df, _ = sanitize_feature_dataframe(
            features_df, self.feature_columns, apply_log1p=True
        )
        transformed = self.pipeline_model.transform(prepared_df)
        with_dist = self._attach_distance_column(transformed)

        # Map distance smoothly onto [0, 100]:
        # distance <= median -> ~[0, 35], threshold -> ~70, >= 1.5 * p95 -> ~95-100
        scale = max(self.threshold_distance - self.median_distance, 1e-6)
        scored = (
            with_dist.withColumn(
                "_z_dist",
                (F.col("centroid_distance") - F.lit(self.median_distance)) / F.lit(scale),
            )
            .withColumn(
                "anomaly_score",
                F.round(
                    F.lit(100.0) / (F.lit(1.0) + F.exp(-(F.col("_z_dist") * F.lit(1.2) - F.lit(0.35)))),
                    2,
                ),
            )
            .withColumn(
                "is_anomalous",
                F.col("centroid_distance") >= F.lit(self.threshold_distance),
            )
            .drop("_z_dist")
        )
        return scored

    def explain_wallet_row(self, feature_row: Dict[str, Any]) -> List[str]:
        return _describe_suspicious_patterns(feature_row, self.population_stats)

    def load_latest(self) -> bool:
        """Load the latest registered Spark anomaly model from ModelRegistry."""
        model, entry = self.registry.load_spark_model(self.MODEL_TYPE)
        if model is None or entry is None:
            return False
        extra = entry.get("extra_metadata") or {}
        self.pipeline_model = model
        self.feature_columns = list(entry.get("feature_columns") or self.feature_columns)
        self.centers = list(extra.get("centers") or [])
        self.median_distance = float(extra.get("median_distance", 1.0))
        self.threshold_distance = float(extra.get("threshold_distance", 2.0))
        self.p95_distance = float(extra.get("p95_distance", 2.5))
        self.population_stats = dict(extra.get("population_stats") or {})
        self.version = entry.get("version")
        return True


def evaluate_isolation_forest_baseline(
    X_train,
    X_test,
    y_test,
    contamination: float = 0.15,
    random_state: int = 42,
) -> Dict[str, Any]:
    """Optional scikit-learn IsolationForest benchmark on labelled test data."""
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.metrics import (
        average_precision_score,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )
    from sklearn.preprocessing import StandardScaler

    scaler = StandardScaler()
    X_tr = scaler.fit_transform(X_train)
    X_te = scaler.transform(X_test)

    iso = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=random_state,
    )
    iso.fit(X_tr)
    raw_scores = -iso.score_samples(X_te)  # higher = more anomalous
    preds = (iso.predict(X_te) == -1).astype(int)
    y_true = np.asarray(y_test).astype(int)

    has_both_classes = len(set(y_true.tolist())) >= 2
    cm = confusion_matrix(y_true, preds, labels=[0, 1]).tolist()
    return {
        "algorithm": "sklearn_isolation_forest",
        "test_samples": int(len(y_true)),
        "positive_samples": int(y_true.sum()),
        "roc_auc": round(float(roc_auc_score(y_true, raw_scores)), 4) if has_both_classes else None,
        "pr_auc": round(float(average_precision_score(y_true, raw_scores)), 4) if has_both_classes else None,
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, preds, zero_division=0)), 4),
        "confusion_matrix": cm,
    }
