"""
End-to-end CLI script to run the BlockWeave Hadoop/Spark + Spark MLlib pipeline:
  1. Ingest sample multi-chain transactions incrementally into HDFS/Parquet.
  2. Run distributed Spark transaction analytics & wallet feature extraction.
  3. Train & evaluate Spark MLlib models (RandomForest, LogisticRegression, GBT,
     K-Means Anomaly Detector + IsolationForest comparison, K-Means Clusterer)
     on the genuine harvested Ethereum dataset (`risk_training_dataset_eth_v4.json`).
  4. Run the measured Python vs Apache Spark throughput benchmark & generate charts.
  5. Run batch Spark ML scoring on extracted wallet features.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bigdata.jobs.transaction_analytics import run_transaction_analytics_job
from src.bigdata.jobs.wallet_aggregation import run_wallet_aggregation_job
from src.bigdata.spark_session import SparkSessionManager
from src.bigdata.transaction_processor import TransactionProcessor
from src.ml.model_evaluation import run_full_ml_training_and_evaluation
from src.ml.prediction_service import WalletMLPredictionService


def main():
    sample_path = ROOT / "data" / "sample_transactions.jsonl"
    if not sample_path.exists():
        from scripts.generate_sample_transactions import generate_sample_dataset

        generate_sample_dataset(sample_path)

    print("1/5 Ingesting sample multi-chain dataset incrementally into Parquet...")
    processor = TransactionProcessor()
    ingest_res = processor.ingest_from_parquet_or_json_file(
        str(sample_path), source_label="sample_transactions_jsonl"
    )
    print(json.dumps(ingest_res, indent=2, default=str))

    print("\n2/5 Running distributed Spark transaction analytics...")
    analytics_res = run_transaction_analytics_job()
    print(
        f"Transactions: {analytics_res['total_transactions']}, "
        f"Wallets: {analytics_res['unique_wallets']}, "
        f"Duration: {analytics_res['processing_duration_seconds']}s, "
        f"Storage: {analytics_res['storage_backend']}"
    )

    print("\n3/5 Running distributed Spark wallet feature aggregation...")
    known_suspicious = ["0x8589427373d6d84e98730d7795d8f6f8731fda16"]
    agg_res = run_wallet_aggregation_job(suspicious_addresses=known_suspicious)
    print(
        f"Extracted {agg_res['wallets_extracted']} wallet feature vectors in "
        f"{agg_res['duration_seconds']}s"
    )

    print("\n4/5 Training & evaluating Spark MLlib models on genuine dataset + benchmarking...")
    eval_res = run_full_ml_training_and_evaluation(
        run_benchmark=True,
        benchmark_sizes=(1000, 5000, 20000),
    )
    print("Supervised comparison:")
    for m in eval_res["supervised"]["model_comparison"]:
        print(
            f"  - {m['algorithm']:24s} acc={m['accuracy']:.4f} prec={m['precision']:.4f} "
            f"rec={m['recall']:.4f} f1={m['f1_score']:.4f} auc={m['roc_auc']}"
        )
    print("Python vs Spark measured benchmark:")
    for r in eval_res["benchmark"]["measured_runs"]:
        print(
            f"  - N={r['dataset_size_tx']:6d}: Python={r['python_seconds']:.4f}s "
            f"({r['python_throughput_tx_per_sec']:.0f} tx/s) | "
            f"Spark={r['spark_seconds']:.4f}s ({r['spark_throughput_tx_per_sec']:.0f} tx/s)"
        )
    print("Generated charts:", eval_res.get("charts"))

    print("\n5/5 Running distributed batch ML scoring on ingested wallets...")
    scorer = WalletMLPredictionService()
    score_res = scorer.run_batch_scoring()
    print(json.dumps(score_res, indent=2, default=str))

    SparkSessionManager.stop()


if __name__ == "__main__":
    main()
