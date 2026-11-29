"""
End-to-end CLI pipeline to fetch ~100,000 unique real Ethereum transactions in
parallel across all 7 Etherscan V2 keys in `backend/eth.env`, ingest them into
BlockWeave's HDFS/Spark Parquet lake, validate data quality, and execute the
full downstream Spark analytics, wallet feature extraction, ML scoring, and
real-data Python vs Spark benchmark.

Usage:
    cd backend
    PYTHONPATH=. ./venv/bin/python scripts/fetch_ethereum_100k.py --target 100000
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bigdata.eth_parallel_collector import (
    CollectorConfig,
    ParallelEthereumCollector,
    validate_parquet_dataset_with_spark,
)
from src.bigdata.feature_extractor import SparkFeatureExtractor
from src.bigdata.hdfs_client import get_hdfs_client
from src.bigdata.jobs.transaction_analytics import run_transaction_analytics_job
from src.bigdata.jobs.wallet_aggregation import run_wallet_aggregation_job
from src.bigdata.spark_session import SparkSessionManager, get_spark_session
from src.bigdata.transaction_processor import TransactionProcessor
from src.ml.anomaly_detection import SparkAnomalyDetector
from src.ml.model_evaluation import (
    BENCHMARK_REPORT_HDFS_PATH,
    EVALUATION_REPORT_HDFS_PATH,
    generate_evaluation_charts,
)
from src.ml.model_registry import ModelRegistry
from src.ml.prediction_service import WalletMLPredictionService
from src.ml.wallet_clustering import SparkWalletClusterer


def _load_known_suspicious_addresses() -> List[str]:
    """Load real positive sanctions/exploit addresses from the harvested dataset."""
    known = {
        "0x8589427373d6d84e98730d7795d8f6f8731fda16",  # Tornado Cash Router
        "0x098b716b8aaf21512996dc57eb0615e2383e2f96",  # Ronin Exploiter
    }
    dataset_path = ROOT / "data" / "risk_training_dataset_eth_v4.json"
    if dataset_path.exists():
        try:
            payload = json.loads(dataset_path.read_text(encoding="utf-8"))
            rows = payload.get("samples", payload) if isinstance(payload, dict) else payload
            for row in rows:
                addr = row.get("wallet_address") or row.get("address")
                if row.get("label") == 1 and addr:
                    known.add(str(addr).lower())
        except Exception:
            pass
    return sorted(known)


def run_real_data_python_vs_spark_benchmark(
    processor: TransactionProcessor,
    sizes: Sequence[int] = (1000, 10000, 50000, 100000),
) -> Dict[str, Any]:
    """Benchmark traditional single-process Python vs PySpark on real Ethereum Parquet data."""
    import pyarrow.parquet as pq
    from pyspark.sql import functions as F

    spark = processor.spark
    eth_df = processor.read_transactions_df(network="ethereum").cache()
    total_available = eth_df.count()

    # Load columns from staging Parquet via PyArrow once for the pure-Python comparator
    staging_dir = ROOT / "data" / "bigdata" / "raw" / "eth_100k_staging"
    py_records: List[tuple] = []
    if staging_dir.exists():
        table = pq.read_table(
            staging_dir,
            columns=["sender_address", "receiver_address", "amount", "fee"],
        )
        senders = table.column("sender_address").to_pylist()
        receivers = table.column("receiver_address").to_pylist()
        amounts = table.column("amount").to_pylist()
        fees = table.column("fee").to_pylist()
        py_records = list(zip(senders, receivers, amounts, fees))

    # Warm up Spark Catalyst/JVM once
    _ = eth_df.limit(500).groupBy("sender_address").agg(F.count("*")).count()

    measured_runs: List[Dict[str, Any]] = []
    try:
        for size in sizes:
            if size > total_available or size > len(py_records):
                continue

            sample_py = py_records[:size]
            t_py0 = time.perf_counter()
            agg: Dict[str, List[float]] = defaultdict(lambda: [0, 0, 0.0, 0.0, 0.0])
            cparties: Dict[str, set] = defaultdict(set)
            for s, r, amt, fee in sample_py:
                st = agg[s]
                st[1] += 1
                st[2] += amt
                if amt > st[3]:
                    st[3] = amt
                st[4] += fee
                cparties[s].add(r)

                rt = agg[r]
                rt[0] += 1
                rt[2] += amt
                if amt > rt[3]:
                    rt[3] = amt
                cparties[r].add(s)
            py_wallets = len(agg)
            py_dur = round(time.perf_counter() - t_py0, 4)

            subset_df = eth_df.limit(size).repartition(16 if size >= 100_000 else 8).cache()
            _ = subset_df.count()  # materialize subset outside timing
            t_sp0 = time.perf_counter()
            out_s = subset_df.select(
                F.col("sender_address").alias("w"),
                F.col("receiver_address").alias("cp"),
                F.lit(0).alias("is_in"),
                F.lit(1).alias("is_out"),
                F.col("amount"),
                F.col("fee"),
            )
            in_s = subset_df.select(
                F.col("receiver_address").alias("w"),
                F.col("sender_address").alias("cp"),
                F.lit(1).alias("is_in"),
                F.lit(0).alias("is_out"),
                F.col("amount"),
                F.lit(0.0).alias("fee"),
            )
            sp_wallets = (
                out_s.unionByName(in_s)
                .groupBy("w")
                .agg(
                    F.sum("is_in").alias("in_tx"),
                    F.sum("is_out").alias("out_tx"),
                    F.sum("amount").alias("vol"),
                    F.max("amount").alias("max_amt"),
                    F.sum("fee").alias("fees"),
                    F.countDistinct("cp").alias("cps"),
                )
                .count()
            )
            sp_dur = round(time.perf_counter() - t_sp0, 4)
            subset_df.unpersist()

            measured_runs.append(
                {
                    "dataset_size_tx": int(size),
                    "python_seconds": py_dur,
                    "spark_seconds": sp_dur,
                    "python_throughput_tx_per_sec": round(size / max(py_dur, 1e-6), 2),
                    "spark_throughput_tx_per_sec": round(size / max(sp_dur, 1e-6), 2),
                    "python_wallets_aggregated": int(py_wallets),
                    "spark_wallets_aggregated": int(sp_wallets),
                    "speedup_python_over_spark": round(sp_dur / max(py_dur, 1e-6), 3),
                }
            )
    finally:
        eth_df.unpersist()

    return {
        "benchmark_type": "measured_local_execution_real_ethereum_mainnet",
        "dataset_source": "real_ethereum_mainnet_parquet_100k",
        "spark_master": spark.sparkContext.master,
        "spark_default_parallelism": spark.sparkContext.defaultParallelism,
        "measured_runs": measured_runs,
        "theoretical_cluster_expectations": (
            "Measured numbers reflect single-node Spark `local[*]` on real Ethereum mainnet "
            "Parquet transactions. At 100k transactions, Spark's JVM task-scheduling overhead "
            "is amortized while Python memory & GC pressure rise linearly. On a multi-node "
            "Spark + HDFS cluster at 10M+ transactions, single-process Python OOMs whereas "
            "Spark scales horizontally across executors."
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch 100k real Ethereum transactions in parallel.")
    parser.add_argument("--env-file", default=str(ROOT / "eth.env"), help="Path to eth.env")
    parser.add_argument("--target", type=int, default=100_000, help="Target unique valid transactions")
    parser.add_argument("--chunk-size", type=int, default=20, help="Blocks per worker chunk")
    parser.add_argument("--per-key-rps", type=float, default=2.0, help="Conservative RPS per key (max free=3)")
    parser.add_argument("--per-key-concurrency", type=int, default=2, help="In-flight requests per key")
    parser.add_argument("--confirmation-buffer", type=int, default=12, help="Blocks behind head")
    parser.add_argument("--fresh", action="store_true", help="Ignore existing checkpoint and restart")
    parser.add_argument("--skip-fetch", action="store_true", help="Skip Etherscan fetching and reuse staging Parquet")
    parser.add_argument("--skip-pipeline", action="store_true", help="Only fetch & ingest Parquet")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    staging_dir = ROOT / "data" / "bigdata" / "raw" / "eth_100k_staging"
    checkpoint_path = ROOT / "data" / "bigdata" / "metadata" / "eth_100k_checkpoint.json"
    report_path = ROOT / "docs" / "bigdata_reports" / "eth_100k_collection_report.json"

    cfg = CollectorConfig(
        env_file=Path(args.env_file),
        staging_dir=staging_dir,
        checkpoint_path=checkpoint_path,
        report_path=report_path,
        target_transactions=args.target,
        chunk_size_blocks=args.chunk_size,
        confirmation_buffer=args.confirmation_buffer,
        per_key_rps=args.per_key_rps,
        per_key_concurrency=args.per_key_concurrency,
    )

    if args.skip_fetch and report_path.exists():
        print("=== STEP 1/6: Reusing previously collected 100k Ethereum staging Parquet ===")
        collection_summary = json.loads(report_path.read_text(encoding="utf-8"))
        print(
            f"Loaded collection report: {collection_summary['unique_transactions_collected']:,} unique txs "
            f"across {collection_summary['blocks_fetched_total']} blocks"
        )
    else:
        print(f"=== STEP 1/6: Parallel Ethereum Mainnet Collection (target={args.target:,} txs) ===")
        collector = ParallelEthereumCollector(cfg)
        collection_summary = asyncio.run(collector.collect(resume=not args.fresh))
        print(json.dumps(
            {k: v for k, v in collection_summary.items() if k != "per_key_metrics"},
            indent=2,
            default=str,
        ))
        print("Per-key stats:")
        for km in collection_summary["per_key_metrics"]:
            print(
                f"  - {km['key_id']} ({km['masked_key']}): blocks={km['blocks_fetched']}, "
                f"txs={km['txs_collected']:,}, reqs={km['requests_sent']}, "
                f"rl_hits={km['rate_limit_hits']}, errs={km['errors']}, retired={km['retired']}"
            )

    print("\n=== STEP 2/6: Distributed Spark Parquet Ingestion into BlockWeave Lake ===")
    hdfs = get_hdfs_client()
    spark = get_spark_session()
    processor = TransactionProcessor(hdfs_client=hdfs, spark_session=spark)
    ingest_result = processor.ingest_parquet_directory(
        str(staging_dir),
        default_network="ethereum",
        source_label="etherscan_v2_parallel_100k",
    )
    print(json.dumps(ingest_result, indent=2, default=str))

    print("\n=== STEP 3/6: Spark SQL Data Quality Validation ===")
    validation_result = validate_parquet_dataset_with_spark(processor, network="ethereum")
    print(json.dumps(validation_result, indent=2, default=str))

    pipeline_report: Dict[str, Any] = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "collection": collection_summary,
        "ingestion": ingest_result,
        "validation": validation_result,
    }

    if not args.skip_pipeline:
        print("\n=== STEP 4/6: Distributed Spark Transaction Analytics ===")
        analytics_res = run_transaction_analytics_job(hdfs_client=hdfs, spark_session=spark)
        print(
            f"Analytics: total_tx={analytics_res['total_transactions']:,}, "
            f"unique_wallets={analytics_res['unique_wallets']:,}, "
            f"dataset_mb={analytics_res['dataset_bytes'] / (1024*1024):.2f}MB, "
            f"duration={analytics_res['processing_duration_seconds']}s, "
            f"throughput={analytics_res['throughput_tx_per_sec']:,.0f} tx/s"
        )
        pipeline_report["analytics"] = analytics_res

        print("\n=== STEP 5/6: Distributed Wallet Aggregation & Spark MLlib Unsupervised Fit + Batch Scoring ===")
        suspicious_addrs = _load_known_suspicious_addresses()
        agg_res = run_wallet_aggregation_job(
            suspicious_addresses=suspicious_addrs,
            hdfs_client=hdfs,
            spark_session=spark,
        )
        print(
            f"Wallet features extracted: {agg_res['wallets_extracted']:,} wallets in "
            f"{agg_res['duration_seconds']}s (suspicious watchlist={len(suspicious_addrs)})"
        )
        pipeline_report["wallet_aggregation"] = agg_res

        # Fit unsupervised Spark Anomaly Detector (contamination=0.05) & Behavioural K-Means Clusterer (k=5)
        # directly on the real 54k+ Ethereum mainnet wallet distribution to avoid covariate shift.
        # Supervised classifier stays trained strictly on the genuine 333-wallet labelled dataset.
        reg = ModelRegistry(hdfs_client=hdfs)
        extractor = SparkFeatureExtractor(hdfs_client=hdfs, spark_session=spark)
        live_features_df = extractor.read_features_df(network="ethereum").cache()
        try:
            anomaly_detector = SparkAnomalyDetector(k=6, contamination=0.05, registry=reg)
            anomaly_fit = anomaly_detector.fit(live_features_df, register=True)
            clusterer = SparkWalletClusterer(k=5, registry=reg)
            clustering_fit = clusterer.fit(live_features_df, register=True)
            print(
                f"Fitted unsupervised Spark models on {anomaly_fit['training_wallets']:,} real ETH wallets: "
                f"anomaly_threshold={anomaly_fit['threshold_distance']:.4f} "
                f"(anomalies_in_pop={anomaly_fit['anomalous_wallets_in_train']:,}), "
                f"clustering_silhouette={clustering_fit['silhouette_score']}"
            )
            pipeline_report["unsupervised_live_fit"] = {
                "anomaly_detector": {
                    k: v for k, v in anomaly_fit.items() if k not in ("centers", "population_stats")
                },
                "wallet_clusterer": clustering_fit,
            }
        finally:
            live_features_df.unpersist()

        scorer = WalletMLPredictionService(hdfs_client=hdfs, spark_session=spark, registry=reg)
        score_res = scorer.run_batch_scoring()
        score_res["supervised_domain_note"] = (
            "Supervised classifier was trained on full-history labelled Ethereum wallets "
            "(risk_training_dataset_eth_v4.json, 333 wallets); short-window block-slice wallets "
            "exhibit natural covariate shift in lifetime features, whereas unsupervised anomaly "
            "detection and K-Means clustering are calibrated directly on the live 54k+ wallet population."
        )
        print(json.dumps(score_res, indent=2, default=str))
        pipeline_report["ml_batch_scoring"] = score_res

        print("\n=== STEP 6/6: Real-Data Python vs Spark Benchmark ===")
        bench_sizes = (
            (1000, 10000, 100000, 500000, 1000000)
            if validation_result["total_rows"] >= 1_000_000
            else (1000, 10000, 50000, 100000)
        )
        bench_res = run_real_data_python_vs_spark_benchmark(
            processor, sizes=bench_sizes
        )
        for run in bench_res["measured_runs"]:
            print(
                f"  N={run['dataset_size_tx']:7,d}: Python={run['python_seconds']:.4f}s "
                f"({run['python_throughput_tx_per_sec']:9,.0f} tx/s) | "
                f"Spark={run['spark_seconds']:.4f}s ({run['spark_throughput_tx_per_sec']:9,.0f} tx/s)"
            )
        pipeline_report["real_data_benchmark"] = bench_res

        # Refresh evaluation report & benchmark chart with the real 100k Ethereum benchmark
        hdfs.write_json(BENCHMARK_REPORT_HDFS_PATH, bench_res, overwrite=True)
        latest_eval = (
            hdfs.read_json(EVALUATION_REPORT_HDFS_PATH)
            if hdfs.exists(EVALUATION_REPORT_HDFS_PATH)
            else None
        )
        if latest_eval:
            latest_eval["benchmark"] = bench_res
            latest_eval["real_dataset_summary"] = {
                "ethereum_transactions": validation_result["total_rows"],
                "ethereum_unique_wallets": validation_result["unique_wallets"],
                "block_range": [validation_result["min_block"], validation_result["max_block"]],
                "all_quality_checks_passed": validation_result["all_checks_passed"],
            }
            charts = generate_evaluation_charts(
                latest_eval,
                benchmark_report=bench_res,
                output_dir=str(ROOT / "docs" / "bigdata_reports"),
            )
            latest_eval["charts"] = charts
            hdfs.write_json(EVALUATION_REPORT_HDFS_PATH, latest_eval, overwrite=True)
            (ROOT / "docs" / "bigdata_reports" / "latest_evaluation.json").write_text(
                json.dumps(latest_eval, indent=2, default=str), encoding="utf-8"
            )
            print("Updated evaluation report & charts:", charts)

    full_report_path = ROOT / "docs" / "bigdata_reports" / "eth_100k_pipeline_report.json"
    full_report_path.write_text(json.dumps(pipeline_report, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved full pipeline report to {full_report_path}")

    SparkSessionManager.stop()


if __name__ == "__main__":
    main()
