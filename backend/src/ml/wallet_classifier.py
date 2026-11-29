"""
Supervised cryptocurrency wallet classification using Apache Spark MLlib.

Compares three Spark MLlib supervised algorithms on genuine labelled datasets:
  - Random Forest (`RandomForestClassifier`)
  - Logistic Regression (`LogisticRegression`)
  - Gradient-Boosted Trees (`GBTClassifier` for binary, `OneVsRest(GBTClassifier)` for multiclass)

Maps predictions to investigative categories:
  - `Normal`
  - `Suspicious`
  - `High Risk`

Never fabricates labels or claims accuracy without genuine labelled test data.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.bigdata.feature_extractor import BEHAVIOURAL_FEATURE_COLUMNS
from src.ml.model_registry import ModelRegistry
from src.ml.preprocessing import (
    build_spark_preprocessing_stages,
    sanitize_feature_dataframe,
    select_informative_columns,
)
from src.utils.logger import logger

CATEGORY_LABELS_3CLASS = {0: "Normal", 1: "Suspicious", 2: "High Risk"}
CATEGORY_LABELS_BINARY = {0: "Normal", 1: "High Risk"}


def probability_to_category(
    risk_probability: float,
    predicted_class: Optional[int] = None,
    num_classes: int = 2,
) -> str:
    """Convert model class/probability into Normal / Suspicious / High Risk."""
    if num_classes >= 3 and predicted_class is not None:
        return CATEGORY_LABELS_3CLASS.get(int(predicted_class), "Normal")
    if risk_probability >= 0.70:
        return "High Risk"
    if risk_probability >= 0.40:
        return "Suspicious"
    return "Normal"


def _compute_classification_metrics(
    predictions_df,
    label_col: str = "label",
    num_classes: int = 2,
) -> Dict[str, Any]:
    """Compute exact Accuracy, Precision, Recall, F1, ROC-AUC, Confusion Matrix, and ROC curve."""
    from pyspark.ml.evaluation import (
        BinaryClassificationEvaluator,
        MulticlassClassificationEvaluator,
    )

    acc_eval = MulticlassClassificationEvaluator(
        labelCol=label_col, predictionCol="prediction", metricName="accuracy"
    )
    prec_eval = MulticlassClassificationEvaluator(
        labelCol=label_col, predictionCol="prediction", metricName="weightedPrecision"
    )
    rec_eval = MulticlassClassificationEvaluator(
        labelCol=label_col, predictionCol="prediction", metricName="weightedRecall"
    )
    f1_eval = MulticlassClassificationEvaluator(
        labelCol=label_col, predictionCol="prediction", metricName="f1"
    )

    accuracy = float(acc_eval.evaluate(predictions_df))
    precision = float(prec_eval.evaluate(predictions_df))
    recall = float(rec_eval.evaluate(predictions_df))
    f1 = float(f1_eval.evaluate(predictions_df))

    # Build exact confusion matrix in Spark (only NxN cells collected!)
    from pyspark.sql import functions as F

    cm_rows = (
        predictions_df.groupBy(
            F.col(label_col).cast("int").alias("actual"),
            F.col("prediction").cast("int").alias("pred"),
        )
        .count()
        .collect()
    )
    n_cls = max(2, num_classes)
    cm = [[0 for _ in range(n_cls)] for _ in range(n_cls)]
    for r in cm_rows:
        a, p = int(r["actual"]), int(r["pred"])
        if 0 <= a < n_cls and 0 <= p < n_cls:
            cm[a][p] = int(r["count"])

    roc_auc: Optional[float] = None
    roc_curve_points: List[Dict[str, float]] = []

    if num_classes == 2 and "rawPrediction" in predictions_df.columns:
        distinct_labels = predictions_df.select(label_col).distinct().count()
        if distinct_labels >= 2:
            bin_eval = BinaryClassificationEvaluator(
                labelCol=label_col,
                rawPredictionCol="rawPrediction",
                metricName="areaUnderROC",
            )
            roc_auc = float(bin_eval.evaluate(predictions_df))

            # Compute compact ROC curve points for UI visualization
            if "probability" in predictions_df.columns:
                scored_pairs = (
                    predictions_df.select(label_col, "probability").collect()
                )
                y_true = [int(r[label_col]) for r in scored_pairs]
                y_prob = [float(r["probability"][1]) for r in scored_pairs]
                try:
                    from sklearn.metrics import roc_curve

                    fpr, tpr, thresholds = roc_curve(y_true, y_prob)
                    step = max(1, len(fpr) // 30)
                    for i in range(0, len(fpr), step):
                        roc_curve_points.append(
                            {
                                "fpr": round(float(fpr[i]), 4),
                                "tpr": round(float(tpr[i]), 4),
                                "threshold": round(float(thresholds[i]), 4)
                                if thresholds[i] < 1e6
                                else 1.0,
                            }
                        )
                    if roc_curve_points and roc_curve_points[-1]["fpr"] < 1.0:
                        roc_curve_points.append({"fpr": 1.0, "tpr": 1.0, "threshold": 0.0})
                except Exception:
                    pass

    return {
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
        "confusion_matrix": cm,
        "class_labels": (
            ["Normal", "Suspicious", "High Risk"]
            if n_cls == 3
            else ["Normal", "High Risk"]
        ),
        "roc_curve": roc_curve_points,
    }


def _stratified_split(df, label_col: str, test_fraction: float, seed: int):
    """Stratified train/test split in Spark preserving class balance."""
    from pyspark.sql import functions as F

    labels = [r[0] for r in df.select(label_col).distinct().collect()]
    train_parts = []
    test_parts = []
    for lbl in labels:
        sub = df.filter(F.col(label_col) == lbl)
        tr, te = sub.randomSplit([1.0 - test_fraction, test_fraction], seed=seed)
        train_parts.append(tr)
        test_parts.append(te)

    train_df = train_parts[0]
    test_df = test_parts[0]
    for p in train_parts[1:]:
        train_df = train_df.unionByName(p)
    for p in test_parts[1:]:
        test_df = test_df.unionByName(p)
    return train_df, test_df


class SparkWalletClassifier:
    """Trains, compares, evaluates, and serves Spark MLlib wallet classifiers."""

    MODEL_TYPE = "wallet_classification"

    def __init__(
        self,
        feature_columns: Optional[Sequence[str]] = None,
        seed: int = 42,
        registry: Optional[ModelRegistry] = None,
    ):
        self.feature_columns = list(feature_columns or BEHAVIOURAL_FEATURE_COLUMNS)
        self.seed = int(seed)
        self.registry = registry or ModelRegistry()
        self.pipeline_model = None
        self.algorithm: Optional[str] = None
        self.num_classes: int = 2
        self.version: Optional[str] = None

    def train_and_compare(
        self,
        labelled_df,
        label_col: str = "label",
        test_fraction: float = 0.25,
        dataset_provenance: str = "labelled_dataset",
        register_best: bool = True,
    ) -> Dict[str, Any]:
        """Train RandomForest, LogisticRegression, and GBT in Spark MLlib and evaluate."""
        from pyspark.ml import Pipeline
        from pyspark.ml.classification import (
            GBTClassifier,
            LogisticRegression,
            OneVsRest,
            RandomForestClassifier,
        )
        from pyspark.sql import functions as F

        df = labelled_df.withColumn(label_col, F.col(label_col).cast("double")).filter(
            F.col(label_col).isNotNull()
        )
        total_rows = df.count()
        distinct_classes = sorted(
            int(r[0]) for r in df.select(label_col).distinct().collect()
        )
        if total_rows < 12 or len(distinct_classes) < 2:
            raise ValueError(
                f"Genuine labelled dataset must have >= 12 rows and >= 2 classes "
                f"(got rows={total_rows}, classes={distinct_classes})."
            )

        num_classes = len(distinct_classes)
        self.num_classes = num_classes
        self.feature_columns = select_informative_columns(df, self.feature_columns)

        prepared_df, proc_cols = sanitize_feature_dataframe(
            df, self.feature_columns, apply_log1p=True
        )
        train_df, test_df = _stratified_split(
            prepared_df, label_col=label_col, test_fraction=test_fraction, seed=self.seed
        )
        train_df = train_df.cache()
        test_df = test_df.cache()

        train_count = train_df.count()
        test_count = test_df.count()
        if train_count < 4 or test_count < 2:
            train_df.unpersist()
            test_df.unpersist()
            raise ValueError(
                f"Stratified split produced too few samples (train={train_count}, test={test_count})."
            )

        class_counts = {
            str(int(r[label_col])): int(r["count"])
            for r in df.groupBy(label_col).count().collect()
        }

        candidates: List[Tuple[str, Any]] = [
            (
                "random_forest",
                RandomForestClassifier(
                    featuresCol="scaled_features",
                    labelCol=label_col,
                    numTrees=60,
                    maxDepth=6,
                    seed=self.seed,
                ),
            ),
            (
                "logistic_regression",
                LogisticRegression(
                    featuresCol="scaled_features",
                    labelCol=label_col,
                    maxIter=50,
                    regParam=0.05,
                    elasticNetParam=0.1,
                ),
            ),
        ]

        if num_classes == 2:
            candidates.append(
                (
                    "gradient_boosted_trees",
                    GBTClassifier(
                        featuresCol="scaled_features",
                        labelCol=label_col,
                        maxIter=30,
                        maxDepth=5,
                        seed=self.seed,
                    ),
                )
            )
        else:
            candidates.append(
                (
                    "gradient_boosted_trees_ovr",
                    OneVsRest(
                        classifier=GBTClassifier(
                            featuresCol="scaled_features",
                            labelCol=label_col,
                            maxIter=25,
                            maxDepth=4,
                            seed=self.seed,
                        ),
                        featuresCol="scaled_features",
                        labelCol=label_col,
                    ),
                )
            )

        comparison: List[Dict[str, Any]] = []
        fitted_models: Dict[str, Any] = {}

        try:
            for algo_name, estimator in candidates:
                t0 = time.perf_counter()
                stages = build_spark_preprocessing_stages(
                    proc_cols, output_features_col="scaled_features"
                )
                pipeline = Pipeline(stages=stages + [estimator])
                model = pipeline.fit(train_df)
                train_time = round(time.perf_counter() - t0, 4)

                t_inf = time.perf_counter()
                preds = model.transform(test_df).cache()
                try:
                    metrics = _compute_classification_metrics(
                        preds, label_col=label_col, num_classes=num_classes
                    )
                    inf_time = round(time.perf_counter() - t_inf, 4)
                finally:
                    preds.unpersist()

                # Extract feature importances when supported (RF / GBT)
                feature_importances: Dict[str, float] = {}
                last_stage = model.stages[-1]
                if hasattr(last_stage, "featureImportances"):
                    imps = last_stage.featureImportances.toArray().tolist()
                    feature_importances = {
                        col: round(float(val), 5)
                        for col, val in zip(self.feature_columns, imps)
                    }

                entry = {
                    "algorithm": algo_name,
                    "training_time_seconds": train_time,
                    "inference_time_seconds": inf_time,
                    "inference_ms_per_wallet": round(
                        (inf_time / max(test_count, 1)) * 1000.0, 3
                    ),
                    "feature_importances": feature_importances,
                    **metrics,
                }
                comparison.append(entry)
                fitted_models[algo_name] = model
        finally:
            train_df.unpersist()
            test_df.unpersist()

        # Select best model by F1-score, breaking ties by ROC-AUC then accuracy
        comparison_sorted = sorted(
            comparison,
            key=lambda m: (
                m["f1_score"],
                m["roc_auc"] if m["roc_auc"] is not None else -1.0,
                m["accuracy"],
            ),
            reverse=True,
        )
        best = comparison_sorted[0]
        self.algorithm = best["algorithm"]
        self.pipeline_model = fitted_models[self.algorithm]

        report = {
            "dataset_provenance": dataset_provenance,
            "total_samples": int(total_rows),
            "train_samples": int(train_count),
            "test_samples": int(test_count),
            "num_classes": num_classes,
            "class_distribution": class_counts,
            "feature_columns": list(self.feature_columns),
            "best_algorithm": self.algorithm,
            "best_metrics": best,
            "model_comparison": comparison_sorted,
            "measurement_type": "measured_holdout_evaluation",
        }

        if register_best:
            reg = self.registry.register_spark_model(
                model_type=self.MODEL_TYPE,
                pipeline_model=self.pipeline_model,
                algorithm=self.algorithm,
                feature_columns=self.feature_columns,
                metrics={
                    "accuracy": best["accuracy"],
                    "precision": best["precision"],
                    "recall": best["recall"],
                    "f1_score": best["f1_score"],
                    "roc_auc": best["roc_auc"],
                },
                extra_metadata={
                    "num_classes": num_classes,
                    "dataset_provenance": dataset_provenance,
                    "train_samples": int(train_count),
                    "test_samples": int(test_count),
                    "model_comparison": comparison_sorted,
                },
            )
            self.version = reg["version"]
            report["model_version"] = self.version

        logger.info(
            f"Spark supervised training complete: best={self.algorithm} "
            f"F1={best['f1_score']} ROC-AUC={best['roc_auc']} (n={total_rows})"
        )
        return report

    def predict_df(self, features_df):
        """Run distributed Spark classification on a wallet features DataFrame."""
        if self.pipeline_model is None:
            raise RuntimeError("Wallet classifier is not fitted or loaded.")

        from pyspark.sql import functions as F
        from pyspark.sql.types import DoubleType, StringType

        prepared_df, _ = sanitize_feature_dataframe(
            features_df, self.feature_columns, apply_log1p=True
        )
        transformed = self.pipeline_model.transform(prepared_df)

        num_classes = self.num_classes

        def _extract_risk_prob(prob_vec, pred_val) -> float:
            if prob_vec is not None:
                arr = prob_vec.toArray()
                if len(arr) >= 2:
                    # For binary: P(class=1); for 3-class: P(Suspicious)*0.5 + P(High Risk)
                    if len(arr) == 2:
                        return float(arr[1])
                    return float(arr[1] * 0.5 + arr[2])
            return float(pred_val or 0.0) / max(num_classes - 1, 1)

        def _to_category(risk_prob, pred_val) -> str:
            return probability_to_category(
                float(risk_prob or 0.0),
                predicted_class=int(pred_val) if pred_val is not None else None,
                num_classes=num_classes,
            )

        prob_udf = F.udf(_extract_risk_prob, DoubleType())
        cat_udf = F.udf(_to_category, StringType())

        if "probability" in transformed.columns:
            out = transformed.withColumn(
                "risk_probability",
                F.round(prob_udf(F.col("probability"), F.col("prediction")), 4),
            )
        else:
            out = transformed.withColumn(
                "risk_probability",
                F.round(F.col("prediction") / F.lit(float(max(num_classes - 1, 1))), 4),
            )

        return out.withColumn(
            "predicted_category",
            cat_udf(F.col("risk_probability"), F.col("prediction")),
        )

    def load_latest(self) -> bool:
        model, entry = self.registry.load_spark_model(self.MODEL_TYPE)
        if model is None or entry is None:
            return False
        extra = entry.get("extra_metadata") or {}
        self.pipeline_model = model
        self.algorithm = entry.get("algorithm")
        self.feature_columns = list(entry.get("feature_columns") or self.feature_columns)
        self.num_classes = int(extra.get("num_classes", 2))
        self.version = entry.get("version")
        return True
