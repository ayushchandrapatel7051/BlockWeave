"""Tests for Spark MLlib anomaly detection, supervised classification, clustering, and evaluation."""
from __future__ import annotations

from pathlib import Path

from src.bigdata.hdfs_client import HDFSClient
from src.bigdata.spark_session import get_spark_session
from src.ml.anomaly_detection import SparkAnomalyDetector
from src.ml.model_evaluation import (
    load_genuine_harvested_eth_dataset,
    run_full_ml_training_and_evaluation,
)
from src.ml.model_registry import ModelRegistry
from src.ml.wallet_classifier import SparkWalletClassifier
from src.ml.wallet_clustering import OWNERSHIP_DISCLAIMER, SparkWalletClusterer


def test_spark_ml_training_evaluation_and_registry(tmp_path):
    hdfs = HDFSClient(
        webhdfs_url="http://127.0.0.1:19999",
        local_fallback_dir=str(tmp_path / "hdfs"),
        allow_local_fallback=True,
        timeout_seconds=1,
    )
    spark = get_spark_session()
    registry = ModelRegistry(model_dir=str(tmp_path / "models"), hdfs_client=hdfs)

    df, provenance = load_genuine_harvested_eth_dataset(spark_session=spark)
    assert df.count() >= 100
    assert "risk_training_dataset_eth_v4.json" in provenance

    # Full training + evaluation + small benchmark
    report = run_full_ml_training_and_evaluation(
        labelled_df=df,
        dataset_provenance=provenance,
        run_benchmark=True,
        benchmark_sizes=(500, 1500),
        hdfs_client=hdfs,
        spark_session=spark,
        registry=registry,
    )

    # 1. Supervised model comparison includes RF, LR, and GBT
    comp = report["supervised"]["model_comparison"]
    algos = {m["algorithm"] for m in comp}
    assert "random_forest" in algos
    assert "logistic_regression" in algos
    assert "gradient_boosted_trees" in algos
    for m in comp:
        assert 0.0 <= m["accuracy"] <= 1.0
        assert 0.0 <= m["precision"] <= 1.0
        assert 0.0 <= m["recall"] <= 1.0
        assert 0.0 <= m["f1_score"] <= 1.0
        assert m["roc_auc"] is not None and 0.0 <= m["roc_auc"] <= 1.0
        assert len(m["confusion_matrix"]) == 2

    # 2. Anomaly detection evaluated against genuine labels
    anom_eval = report["anomaly_detection"]["spark_kmeans_distance_evaluation"]
    assert anom_eval["algorithm"] == SparkAnomalyDetector.ALGORITHM_NAME
    assert anom_eval["test_samples"] >= 100
    assert anom_eval["roc_auc"] is not None
    iso_eval = report["anomaly_detection"]["isolation_forest_comparison"]
    assert iso_eval["algorithm"] == "sklearn_isolation_forest"

    # 3. Clustering preserves non-ownership disclaimer and Silhouette score
    cl = report["clustering"]
    assert cl["disclaimer"] == OWNERSHIP_DISCLAIMER
    assert cl["k"] >= 2
    assert cl["silhouette_score"] is not None

    # 4. Measured benchmark ran for requested sizes
    runs = report["benchmark"]["measured_runs"]
    assert [r["dataset_size_tx"] for r in runs] == [500, 1500]
    for r in runs:
        assert r["python_seconds"] >= 0
        assert r["spark_seconds"] > 0

    # 5. Charts were created
    assert len(report["charts"]) >= 3
    for chart_path in report["charts"]:
        assert Path(chart_path).exists()

    # 6. Registry reload works for all three Spark MLlib models
    clf_reload = SparkWalletClassifier(registry=registry)
    assert clf_reload.load_latest() is True
    anom_reload = SparkAnomalyDetector(registry=registry)
    assert anom_reload.load_latest() is True
    clu_reload = SparkWalletClusterer(registry=registry)
    assert clu_reload.load_latest() is True
