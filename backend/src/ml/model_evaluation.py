"""
Model evaluation, genuine-dataset loading, Python vs Spark benchmarking, and chart generation.

Strictly distinguishes measured empirical evaluation results from theoretical
scaling expectations and never fabricates labels, scores, or benchmark figures.
"""
from __future__ import annotations

import json
import math
import random
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from src.utils.time_utils import utc_iso_now
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from src.bigdata.feature_extractor import (
    BEHAVIOURAL_FEATURE_COLUMNS,
    SparkFeatureExtractor,
)
from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.spark_session import get_spark_session
from src.bigdata.transaction_processor import get_transaction_spark_schema
from src.ml.anomaly_detection import (
    SparkAnomalyDetector,
    evaluate_isolation_forest_baseline,
)
from src.ml.model_registry import ModelRegistry
from src.ml.wallet_classifier import SparkWalletClassifier
from src.ml.wallet_clustering import SparkWalletClusterer
from src.utils.config import settings
from src.utils.logger import logger

EVALUATION_REPORT_HDFS_PATH = "processed/ml/latest_evaluation.json"
BENCHMARK_REPORT_HDFS_PATH = "processed/ml/latest_benchmark.json"


def load_genuine_harvested_eth_dataset(
    dataset_path: Optional[str] = None,
    spark_session=None,
):
    """Load BlockWeave's genuinely harvested Ethereum labelled wallet dataset into Spark.

    Maps the existing `risk_training_dataset_eth_v4.json` (333 real mainnet wallets
    harvested from the sanctions registry and ambient mainnet addresses) onto the
    canonical Spark behavioural feature columns without fabricating any labels.
    """
    spark = spark_session or get_spark_session()
    candidates = [
        Path(dataset_path) if dataset_path else None,
        Path("data/risk_training_dataset_eth_v4.json"),
        Path("backend/data/risk_training_dataset_eth_v4.json"),
        Path(__file__).resolve().parents[2] / "data" / "risk_training_dataset_eth_v4.json",
    ]
    resolved = next((p for p in candidates if p is not None and p.exists()), None)
    if resolved is None:
        raise FileNotFoundError(
            "Genuine harvested dataset risk_training_dataset_eth_v4.json not found."
        )

    payload = json.loads(resolved.read_text(encoding="utf-8"))
    samples = payload.get("samples") or []
    rows: List[Dict[str, Any]] = []

    for item in samples:
        feat = item.get("features") or {}
        graph_feat = feat.get("graph") or {}
        label = item.get("label")
        if label is None:
            continue
        tx_count = int(feat.get("transaction_count") or 0)
        in_deg = int(graph_feat.get("in_degree") or 0)
        out_deg = int(graph_feat.get("out_degree") or 0)
        total_deg = max(1, in_deg + out_deg)
        in_tx = int(round(tx_count * (in_deg / total_deg))) if (in_deg + out_deg) > 0 else int(tx_count // 2)
        out_tx = max(0, tx_count - in_tx)
        total_vol = float(feat.get("total_volume") or 0.0)
        in_ratio = float(feat.get("in_out_ratio") or 0.5)
        in_vol = float(total_vol * max(0.0, min(1.0, in_ratio)))
        out_vol = max(0.0, total_vol - in_vol)
        vol_ratio = min(1000.0, in_vol / out_vol) if out_vol > 0 else (1000.0 if in_vol > 0 else 0.0)
        age_days = max(1.0 / 24.0, float(feat.get("wallet_age_days") or 0.0))
        risky_neighbors = int(graph_feat.get("risky_neighbor_count") or 0)
        unique_cp = int(feat.get("unique_counterparties") or total_deg)
        tx_vel_hr = float(feat.get("tx_velocity_per_hour") or 0.0)
        tx_freq_day = tx_vel_hr * 24.0 if tx_vel_hr > 0 else float(max(tx_count, 1)) / age_days

        rows.append(
            {
                "network": (item.get("chain") or "ethereum").lower(),
                "wallet_address": str(item.get("wallet_address") or "").lower(),
                "label": float(int(label)),
                "label_source": str(item.get("label_source") or "unknown"),
                "total_incoming_tx": float(in_tx),
                "total_outgoing_tx": float(out_tx),
                "total_tx_count": float(max(tx_count, in_tx + out_tx)),
                "total_incoming_volume": in_vol,
                "total_outgoing_volume": out_vol,
                "total_volume": total_vol,
                "avg_tx_amount": float(feat.get("avg_tx_value") or 0.0),
                "max_tx_amount": float(feat.get("max_tx_value") or 0.0),
                "std_tx_amount": float(feat.get("std_tx_value") or 0.0),
                "unique_counterparties": float(unique_cp),
                "tx_frequency_per_day": float(tx_freq_day),
                "incoming_to_outgoing_volume_ratio": float(vol_ratio),
                "avg_time_between_tx_sec": float(feat.get("avg_time_between_tx") or 0.0),
                "activity_hour_entropy": float(feat.get("activity_hour_entropy") or 0.0),
                "night_tx_ratio": float(feat.get("night_tx_ratio") or 0.0),
                "avg_fee": float(feat.get("avg_fee") or 0.0),
                "suspicious_interaction_count": float(risky_neighbors),
                "suspicious_interaction_ratio": (
                    float(risky_neighbors) / max(float(unique_cp), 1.0)
                ),
                "active_span_days": float(feat.get("wallet_age_days") or 0.0),
            }
        )

    df = spark.createDataFrame(rows)
    provenance = (
        f"BlockWeave genuine harvested Ethereum dataset ({resolved.name}, "
        f"{len(rows)} real wallets: sanctions/exploit registry vs ambient mainnet)"
    )
    return df, provenance


def evaluate_anomaly_detector_on_labels(
    detector: SparkAnomalyDetector,
    labelled_df,
    label_col: str = "label",
) -> Dict[str, Any]:
    """Evaluate fitted Spark anomaly detector against genuine binary ground-truth labels."""
    import numpy as np
    from sklearn.metrics import (
        average_precision_score,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )

    scored = detector.score_df(labelled_df)
    rows = scored.select(label_col, "anomaly_score", "is_anomalous").collect()
    y_true = np.array([int(r[label_col] > 0) for r in rows], dtype=int)
    scores = np.array([float(r["anomaly_score"]) for r in rows], dtype=float)
    preds = np.array([1 if r["is_anomalous"] else 0 for r in rows], dtype=int)

    has_both = len(set(y_true.tolist())) >= 2
    cm = confusion_matrix(y_true, preds, labels=[0, 1]).tolist()
    return {
        "algorithm": detector.ALGORITHM_NAME,
        "test_samples": int(len(y_true)),
        "positive_samples": int(y_true.sum()),
        "roc_auc": round(float(roc_auc_score(y_true, scores)), 4) if has_both else None,
        "pr_auc": round(float(average_precision_score(y_true, scores)), 4) if has_both else None,
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, preds, zero_division=0)), 4),
        "confusion_matrix": cm,
    }


def _pure_python_wallet_feature_extraction(
    tx_rows: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, float]]:
    """Traditional single-threaded Python wallet aggregation baseline for benchmarking."""
    per_wallet: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "in_tx": 0,
            "out_tx": 0,
            "in_vol": 0.0,
            "out_vol": 0.0,
            "amounts": [],
            "fees": [],
            "counterparties": set(),
            "timestamps": [],
            "hours": defaultdict(int),
        }
    )

    for tx in tx_rows:
        s = tx["sender_address"]
        r = tx["receiver_address"]
        amt = float(tx["amount"])
        fee = float(tx["fee"])
        ts = tx["timestamp"]
        ts_sec = ts.timestamp()
        hr = ts.hour

        ws = per_wallet[s]
        ws["out_tx"] += 1
        ws["out_vol"] += amt
        ws["amounts"].append(amt)
        ws["fees"].append(fee)
        ws["counterparties"].add(r)
        ws["timestamps"].append(ts_sec)
        ws["hours"][hr] += 1

        wr = per_wallet[r]
        wr["in_tx"] += 1
        wr["in_vol"] += amt
        wr["amounts"].append(amt)
        wr["fees"].append(fee)
        wr["counterparties"].add(s)
        wr["timestamps"].append(ts_sec)
        wr["hours"][hr] += 1

    out: Dict[str, Dict[str, float]] = {}
    for addr, st in per_wallet.items():
        n = st["in_tx"] + st["out_tx"]
        total_vol = st["in_vol"] + st["out_vol"]
        ts_sorted = sorted(st["timestamps"])
        span_days = (ts_sorted[-1] - ts_sorted[0]) / 86400.0 if len(ts_sorted) > 1 else 0.0
        avg_gap = (
            sum(ts_sorted[i] - ts_sorted[i - 1] for i in range(1, len(ts_sorted)))
            / (len(ts_sorted) - 1)
            if len(ts_sorted) > 1
            else 0.0
        )
        entropy = 0.0
        for cnt in st["hours"].values():
            p = cnt / n
            if p > 0:
                entropy -= p * math.log2(p)
        out[addr] = {
            "total_tx_count": float(n),
            "total_volume": total_vol,
            "avg_tx_amount": total_vol / n if n else 0.0,
            "max_tx_amount": max(st["amounts"]) if st["amounts"] else 0.0,
            "unique_counterparties": float(len(st["counterparties"])),
            "tx_frequency_per_day": n / max(span_days, 1.0 / 24.0),
            "avg_time_between_tx_sec": avg_gap,
            "activity_hour_entropy": entropy,
        }
    return out


def _generate_benchmark_transactions(count: int, seed: int = 42) -> List[Dict[str, Any]]:
    """Generate deterministic standardized transaction records purely for throughput benchmarking."""
    rng = random.Random(seed)
    n_wallets = max(50, min(count // 5, 5000))
    wallets = [f"0x{i:040x}" for i in range(1, n_wallets + 1)]
    base_ts = datetime(2026, 1, 1, 0, 0, 0)
    rows: List[Dict[str, Any]] = []
    for idx in range(count):
        s = wallets[rng.randrange(n_wallets)]
        r = wallets[rng.randrange(n_wallets)]
        if r == s:
            r = wallets[(rng.randrange(n_wallets - 1) + 1) % n_wallets]
        rows.append(
            {
                "tx_hash": f"0x{idx:064x}",
                "network": "ethereum",
                "sender_address": s,
                "receiver_address": r,
                "amount": round(rng.expovariate(0.5), 6),
                "timestamp": base_ts + timedelta(seconds=idx * 15),
                "fee": round(rng.uniform(0.0001, 0.01), 6),
                "block_number": 19_000_000 + (idx // 50),
                "asset": "ETH",
            }
        )
    return rows


def run_python_vs_spark_benchmark(
    dataset_sizes: Sequence[int] = (1000, 5000, 20000),
    hdfs_client: Optional[HDFSClient] = None,
    spark_session=None,
) -> Dict[str, Any]:
    """Measure pure-Python vs Spark feature-extraction runtime and throughput."""
    hdfs = hdfs_client or get_hdfs_client()
    spark = spark_session or get_spark_session()
    extractor = SparkFeatureExtractor(hdfs_client=hdfs, spark_session=spark)
    schema = get_transaction_spark_schema()

    # Warm up Spark JVM once so cold-start overhead does not distort the smallest size
    warmup_df = spark.createDataFrame(_generate_benchmark_transactions(100, seed=7), schema=schema)
    extractor.extract_features_df(warmup_df).count()

    measured_runs: List[Dict[str, Any]] = []
    for size in dataset_sizes:
        tx_rows = _generate_benchmark_transactions(int(size), seed=42)

        t_py0 = time.perf_counter()
        py_res = _pure_python_wallet_feature_extraction(tx_rows)
        py_time = time.perf_counter() - t_py0

        # Pre-materialize Spark Parquet so Spark benchmark measures distributed processing
        # (reading Parquet + extracting features), matching production HDFS/Parquet workflows.
        bench_parquet = hdfs.resolve_spark_path(f"tmp/benchmark_tx_{size}.parquet")
        spark.createDataFrame(tx_rows, schema=schema).repartition(4).write.mode("overwrite").parquet(
            bench_parquet
        )

        t_sp0 = time.perf_counter()
        sp_df = spark.read.parquet(bench_parquet)
        sp_wallets = extractor.extract_features_df(sp_df).count()
        sp_time = time.perf_counter() - t_sp0

        measured_runs.append(
            {
                "dataset_size_tx": int(size),
                "wallets_aggregated": int(sp_wallets),
                "python_wallets_aggregated": int(len(py_res)),
                "python_seconds": round(py_time, 4),
                "spark_seconds": round(sp_time, 4),
                "python_throughput_tx_per_sec": round(size / max(py_time, 1e-6), 2),
                "spark_throughput_tx_per_sec": round(size / max(sp_time, 1e-6), 2),
                "spark_vs_python_speedup": round(py_time / max(sp_time, 1e-6), 3),
            }
        )

    result = {
        "generated_at": utc_iso_now(),
        "spark_master": spark.sparkContext.master,
        "spark_default_parallelism": spark.sparkContext.defaultParallelism,
        "measurement_type": "measured_local_benchmark",
        "measured_runs": measured_runs,
        "theoretical_scalability_notes": (
            "In single-node local mode on small datasets (<50k rows), Spark incurs JVM task "
            "scheduling and Parquet serialization overhead, so single-threaded Python can be "
            "faster at small N. Spark's advantage is horizontal scaling across multi-worker "
            "executors and out-of-core Parquet partitioning when datasets exceed single-machine RAM "
            "(10M+ transactions)."
        ),
    }
    hdfs.write_json(BENCHMARK_REPORT_HDFS_PATH, result, overwrite=True)
    return result


def generate_evaluation_charts(
    evaluation_report: Dict[str, Any],
    benchmark_report: Optional[Dict[str, Any]] = None,
    output_dir: Optional[str] = None,
) -> List[str]:
    """Generate Matplotlib PNG charts for model comparison, ROC curves, confusion matrix, and benchmarks."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out = Path(output_dir or settings.BIGDATA_REPORTS_DIR).resolve()
    out.mkdir(parents=True, exist_ok=True)
    saved_files: List[str] = []

    plt.style.use("dark_background")

    # 1. Supervised model comparison bar chart
    comp = (evaluation_report.get("supervised") or {}).get("model_comparison") or []
    if comp:
        algos = [c["algorithm"] for c in comp]
        metrics_keys = ["accuracy", "precision", "recall", "f1_score"]
        x = np.arange(len(algos))
        width = 0.18
        fig, ax = plt.subplots(figsize=(9, 4.8))
        colors = ["#f5a524", "#6ba3ff", "#57c78a", "#c084fc"]
        for i, mk in enumerate(metrics_keys):
            vals = [float(c.get(mk) or 0.0) for c in comp]
            ax.bar(x + (i - 1.5) * width, vals, width, label=mk.replace("_", " ").title(), color=colors[i])
        ax.set_xticks(x)
        ax.set_xticklabels(algos, rotation=15)
        ax.set_ylim(0, 1.08)
        ax.set_ylabel("Score")
        ax.set_title("Spark MLlib Supervised Classifier Comparison (Measured Holdout)")
        ax.legend(loc="lower right")
        ax.grid(axis="y", alpha=0.2)
        p1 = out / "model_comparison.png"
        fig.tight_layout()
        fig.savefig(p1, dpi=140)
        plt.close(fig)
        saved_files.append(str(p1))

        # 2. ROC curves
        has_roc = any(c.get("roc_curve") for c in comp)
        if has_roc:
            fig, ax = plt.subplots(figsize=(6.5, 5.2))
            for idx, c in enumerate(comp):
                pts = c.get("roc_curve") or []
                if not pts:
                    continue
                fprs = [p["fpr"] for p in pts]
                tprs = [p["tpr"] for p in pts]
                auc = c.get("roc_auc")
                label = f"{c['algorithm']} (AUC={auc:.3f})" if auc is not None else c["algorithm"]
                ax.plot(fprs, tprs, label=label, linewidth=2, color=colors[idx % len(colors)])
            ax.plot([0, 1], [0, 1], "--", color="#7a8794", linewidth=1, label="Random Baseline")
            ax.set_xlabel("False Positive Rate")
            ax.set_ylabel("True Positive Rate")
            ax.set_title("ROC Curves — Spark MLlib Wallet Classifiers")
            ax.legend(loc="lower right")
            ax.grid(alpha=0.2)
            p2 = out / "roc_curves.png"
            fig.tight_layout()
            fig.savefig(p2, dpi=140)
            plt.close(fig)
            saved_files.append(str(p2))

        # 3. Best model confusion matrix
        best = (evaluation_report.get("supervised") or {}).get("best_metrics") or comp[0]
        cm = best.get("confusion_matrix")
        labels = best.get("class_labels") or [str(i) for i in range(len(cm or []))]
        if cm:
            arr = np.array(cm)
            fig, ax = plt.subplots(figsize=(5.5, 4.8))
            im = ax.imshow(arr, cmap="YlOrBr")
            ax.set_xticks(range(len(labels)))
            ax.set_yticks(range(len(labels)))
            ax.set_xticklabels(labels)
            ax.set_yticklabels(labels)
            ax.set_xlabel("Predicted")
            ax.set_ylabel("Actual")
            ax.set_title(f"Confusion Matrix — {best.get('algorithm')}")
            for i in range(arr.shape[0]):
                for j in range(arr.shape[1]):
                    ax.text(j, i, str(arr[i, j]), ha="center", va="center", color="black" if arr[i, j] > arr.max() / 2 else "white", fontsize=12, fontweight="bold")
            fig.colorbar(im, ax=ax, fraction=0.046)
            p3 = out / "confusion_matrix.png"
            fig.tight_layout()
            fig.savefig(p3, dpi=140)
            plt.close(fig)
            saved_files.append(str(p3))

    # 4. Python vs Spark benchmark chart
    runs = (benchmark_report or {}).get("measured_runs") or []
    if runs:
        sizes = [r["dataset_size_tx"] for r in runs]
        py_sec = [r["python_seconds"] for r in runs]
        sp_sec = [r["spark_seconds"] for r in runs]
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot(sizes, py_sec, "o-", label="Single-Threaded Python", color="#6ba3ff", linewidth=2)
        ax.plot(sizes, sp_sec, "s-", label="Apache Spark (PySpark)", color="#f5a524", linewidth=2)
        ax.set_xlabel("Transactions Processed")
        ax.set_ylabel("Processing Time (seconds)")
        ax.set_title("Measured Processing Time: Python vs Apache Spark")
        ax.legend()
        ax.grid(alpha=0.2)
        p4 = out / "spark_vs_python_benchmark.png"
        fig.tight_layout()
        fig.savefig(p4, dpi=140)
        plt.close(fig)
        saved_files.append(str(p4))

    return saved_files


def run_full_ml_training_and_evaluation(
    labelled_df=None,
    dataset_provenance: Optional[str] = None,
    run_benchmark: bool = True,
    benchmark_sizes: Sequence[int] = (1000, 5000, 15000),
    hdfs_client: Optional[HDFSClient] = None,
    spark_session=None,
    registry: Optional[ModelRegistry] = None,
) -> Dict[str, Any]:
    """Train and evaluate Spark MLlib classification, anomaly detection, and clustering."""
    hdfs = hdfs_client or get_hdfs_client()
    spark = spark_session or get_spark_session()
    reg = registry or ModelRegistry(hdfs_client=hdfs)

    if labelled_df is None:
        labelled_df, provenance = load_genuine_harvested_eth_dataset(spark_session=spark)
    else:
        provenance = dataset_provenance or "supplied_labelled_dataset"

    labelled_df = labelled_df.cache()
    try:
        # 1. Supervised classification (RandomForest vs LogisticRegression vs GBT)
        classifier = SparkWalletClassifier(registry=reg)
        supervised_report = classifier.train_and_compare(
            labelled_df,
            label_col="label",
            dataset_provenance=provenance,
            register_best=True,
        )

        # 2. Unsupervised anomaly detection (Spark K-Means distance + sklearn IsolationForest comparison)
        anomaly_detector = SparkAnomalyDetector(k=5, contamination=0.15, registry=reg)
        anomaly_fit = anomaly_detector.fit(labelled_df, register=True)
        spark_anomaly_eval = evaluate_anomaly_detector_on_labels(
            anomaly_detector, labelled_df, label_col="label"
        )

        # Comparative scikit-learn IsolationForest evaluation on a stratified holdout split
        from sklearn.model_selection import train_test_split

        active_cols = anomaly_detector.feature_columns
        pdf = labelled_df.select(*active_cols, "label").toPandas().fillna(0.0)
        X_all = pdf[active_cols].to_numpy(dtype=float)
        y_all = (pdf["label"].to_numpy(dtype=float) > 0).astype(int)
        X_tr, X_te, _, y_te = train_test_split(
            X_all, y_all, test_size=0.25, stratify=y_all, random_state=42
        )
        iso_eval = evaluate_isolation_forest_baseline(
            X_tr, X_te, y_te, contamination=0.15
        )

        # 3. Behavioural wallet clustering (Spark K-Means)
        clusterer = SparkWalletClusterer(k=4, registry=reg)
        clustering_report = clusterer.fit(labelled_df, register=True)
    finally:
        labelled_df.unpersist()

    benchmark_report = (
        run_python_vs_spark_benchmark(
            dataset_sizes=benchmark_sizes, hdfs_client=hdfs, spark_session=spark
        )
        if run_benchmark
        else None
    )

    full_report = {
        "generated_at": utc_iso_now(),
        "dataset_provenance": provenance,
        "supervised": supervised_report,
        "anomaly_detection": {
            "fit_summary": {
                k: v
                for k, v in anomaly_fit.items()
                if k not in ("centers", "population_stats")
            },
            "spark_kmeans_distance_evaluation": spark_anomaly_eval,
            "isolation_forest_comparison": iso_eval,
        },
        "clustering": clustering_report,
        "benchmark": benchmark_report,
    }

    charts = generate_evaluation_charts(full_report, benchmark_report)
    full_report["charts"] = charts

    # Persist evaluation report locally and on HDFS
    out_dir = Path(settings.BIGDATA_REPORTS_DIR).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest_evaluation.json").write_text(
        json.dumps(full_report, indent=2, default=str), encoding="utf-8"
    )
    hdfs.write_json(EVALUATION_REPORT_HDFS_PATH, full_report, overwrite=True)

    return full_report
