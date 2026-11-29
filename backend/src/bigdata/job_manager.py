"""
Asynchronous Spark & ML job orchestrator for BlockWeave.

Executes long-running Apache Spark jobs (transaction analytics, distributed
wallet aggregation, ML training/evaluation, batch scoring, benchmarks) on a
dedicated background worker pool so FastAPI HTTP requests never block.
"""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.bigdata.hdfs_client import HDFSClient, get_hdfs_client
from src.bigdata.jobs.transaction_analytics import run_transaction_analytics_job
from src.bigdata.jobs.wallet_aggregation import run_wallet_aggregation_job
from src.bigdata.transaction_processor import TransactionProcessor
from src.ml.model_evaluation import (
    run_full_ml_training_and_evaluation,
    run_python_vs_spark_benchmark,
)
from src.ml.prediction_service import WalletMLPredictionService
from src.utils.logger import logger

JOBS_STATE_HDFS_PATH = "metadata/spark_jobs.json"
VALID_JOB_TYPES = frozenset(
    {
        "full_pipeline",
        "transaction_analytics",
        "wallet_aggregation",
        "ml_training",
        "batch_scoring",
        "benchmark",
    }
)


def _find_sample_transactions_file() -> Optional[Path]:
    candidates = [
        Path("data/sample_transactions.jsonl"),
        Path("backend/data/sample_transactions.jsonl"),
        Path(__file__).resolve().parents[2] / "data" / "sample_transactions.jsonl",
    ]
    return next((p for p in candidates if p.exists()), None)


class SparkJobManager:
    """Thread-safe asynchronous Spark job submission and status tracker."""

    def __init__(
        self,
        hdfs_client: Optional[HDFSClient] = None,
        max_workers: int = 2,
    ):
        self.hdfs = hdfs_client or get_hdfs_client()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="spark-job"
        )
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._load_persisted_jobs()

    def _load_persisted_jobs(self) -> None:
        if self.hdfs.exists(JOBS_STATE_HDFS_PATH):
            try:
                data = self.hdfs.read_json(JOBS_STATE_HDFS_PATH)
                if isinstance(data, dict):
                    self._jobs = data
            except Exception as exc:
                logger.warning(f"Could not load persisted job history: {exc}")

    def _persist_jobs(self) -> None:
        # Keep most recent 100 jobs in manifest
        items = sorted(
            self._jobs.values(),
            key=lambda j: j.get("created_at") or "",
            reverse=True,
        )[:100]
        trimmed = {j["job_id"]: j for j in items}
        self._jobs = trimmed
        try:
            self.hdfs.write_json(JOBS_STATE_HDFS_PATH, trimmed, overwrite=True)
        except Exception as exc:
            logger.warning(f"Failed to persist Spark job state: {exc}")

    def _sync_job_to_db(self, record: Dict[str, Any]) -> None:
        """Best-effort persistence to PostgreSQL `bigdata_jobs` table."""
        try:
            from src.database.session import SessionLocal
            from src.models import BigDataJob

            db = SessionLocal()
            try:
                job_uuid = uuid.UUID(record["job_id"])
                row = db.query(BigDataJob).filter(BigDataJob.id == job_uuid).first()
                if row is None:
                    row = BigDataJob(
                        id=job_uuid,
                        job_type=record["job_type"],
                        network=record.get("network"),
                        parameters=record.get("parameters"),
                        submitted_by=record.get("submitted_by"),
                    )
                    db.add(row)
                row.status = record["status"]
                row.progress_message = record.get("progress_message")
                row.records_processed = record.get("records_processed")
                row.duration_seconds = record.get("duration_seconds")
                row.result = record.get("result")
                row.error_message = record.get("error_message")
                if record.get("started_at"):
                    row.started_at = datetime.fromisoformat(
                        record["started_at"].rstrip("Z")
                    )
                if record.get("completed_at"):
                    row.completed_at = datetime.fromisoformat(
                        record["completed_at"].rstrip("Z")
                    )
                db.commit()
            finally:
                db.close()
        except Exception as exc:
            logger.debug(f"PostgreSQL bigdata_jobs sync skipped: {exc}")

    def submit_job(
        self,
        job_type: str,
        network: Optional[str] = None,
        parameters: Optional[Dict[str, Any]] = None,
        submitted_by: str = "analyst",
    ) -> Dict[str, Any]:
        """Enqueue a Spark job asynchronously and return its tracking record immediately."""
        if job_type not in VALID_JOB_TYPES:
            raise ValueError(
                f"Unsupported job_type '{job_type}'. Valid types: {sorted(VALID_JOB_TYPES)}"
            )

        job_id = str(uuid.uuid4())
        now_iso = datetime.utcnow().isoformat() + "Z"
        record: Dict[str, Any] = {
            "job_id": job_id,
            "job_type": job_type,
            "status": "queued",
            "network": network.lower() if network else None,
            "progress_message": "Job queued for Spark execution",
            "records_processed": 0,
            "duration_seconds": None,
            "parameters": parameters or {},
            "result": None,
            "error_message": None,
            "submitted_by": submitted_by,
            "created_at": now_iso,
            "started_at": None,
            "completed_at": None,
        }

        with self._lock:
            self._jobs[job_id] = record
            self._persist_jobs()
            initial_snapshot = dict(record)
        self._sync_job_to_db(initial_snapshot)

        self._executor.submit(self._run_job, job_id)
        return initial_snapshot

    def _update_job(self, job_id: str, **updates: Any) -> Dict[str, Any]:
        with self._lock:
            rec = self._jobs[job_id]
            rec.update(updates)
            self._persist_jobs()
            snapshot = dict(rec)
        self._sync_job_to_db(snapshot)
        return snapshot

    def _run_job(self, job_id: str) -> None:
        started = time.perf_counter()
        self._update_job(
            job_id,
            status="running",
            started_at=datetime.utcnow().isoformat() + "Z",
            progress_message="Initializing SparkSession",
        )
        rec = self.get_job(job_id) or {}
        job_type = rec.get("job_type")
        network = rec.get("network")
        params = rec.get("parameters") or {}

        try:
            records_processed = 0
            result: Dict[str, Any] = {}

            if job_type == "transaction_analytics":
                self._update_job(job_id, progress_message="Running distributed Spark transaction analytics")
                result = run_transaction_analytics_job(network=network, hdfs_client=self.hdfs)
                records_processed = int(result.get("total_transactions", 0))

            elif job_type == "wallet_aggregation":
                self._update_job(job_id, progress_message="Aggregating wallet behavioural features in Spark")
                result = run_wallet_aggregation_job(network=network, hdfs_client=self.hdfs)
                records_processed = int(result.get("transactions_processed", 0))

            elif job_type == "ml_training":
                self._update_job(job_id, progress_message="Training & evaluating Spark MLlib models")
                run_bench = bool(params.get("run_benchmark", True))
                bench_sizes = params.get("benchmark_sizes") or [1000, 5000, 15000]
                result = run_full_ml_training_and_evaluation(
                    run_benchmark=run_bench,
                    benchmark_sizes=bench_sizes,
                    hdfs_client=self.hdfs,
                )
                records_processed = int(
                    (result.get("supervised") or {}).get("total_samples", 0)
                )

            elif job_type == "batch_scoring":
                self._update_job(job_id, progress_message="Scoring wallet features with Spark MLlib models")
                svc = WalletMLPredictionService(hdfs_client=self.hdfs)
                result = svc.run_batch_scoring(network=network)
                records_processed = int(result.get("wallets_scored", 0))

            elif job_type == "benchmark":
                self._update_job(job_id, progress_message="Running Python vs Apache Spark benchmark")
                sizes = params.get("dataset_sizes") or [1000, 5000, 20000]
                result = run_python_vs_spark_benchmark(
                    dataset_sizes=sizes, hdfs_client=self.hdfs
                )
                records_processed = sum(int(s) for s in sizes)

            elif job_type == "full_pipeline":
                processor = TransactionProcessor(hdfs_client=self.hdfs)
                ingestion_summary = None

                # Optional live wallet fetch
                wallet_addr = params.get("wallet_address")
                if wallet_addr:
                    self._update_job(
                        job_id,
                        progress_message=f"Collecting live transactions for {wallet_addr}",
                    )
                    ingestion_summary = asyncio.run(
                        processor.collect_from_blockchain_api(
                            wallet_address=wallet_addr,
                            chain=network or "ethereum",
                            limit=int(params.get("tx_limit", 200)),
                        )
                    )
                elif params.get("ingest_sample_dataset"):
                    sample_file = _find_sample_transactions_file()
                    if sample_file is not None:
                        self._update_job(
                            job_id,
                            progress_message="Ingesting sample multi-chain dataset into HDFS Parquet",
                        )
                        ingestion_summary = processor.ingest_from_parquet_or_json_file(
                            str(sample_file), source_label="sample_transactions_jsonl"
                        )

                self._update_job(job_id, progress_message="Running distributed Spark transaction analytics")
                analytics = run_transaction_analytics_job(network=network, hdfs_client=self.hdfs)

                self._update_job(job_id, progress_message="Extracting distributed wallet behavioural features")
                aggregation = run_wallet_aggregation_job(network=network, hdfs_client=self.hdfs)

                ml_service = WalletMLPredictionService(hdfs_client=self.hdfs)
                loaded = ml_service.ensure_models_loaded()
                training_summary = None
                if params.get("retrain_models") or not all(loaded.values()):
                    self._update_job(job_id, progress_message="Training & evaluating Spark MLlib models")
                    training_summary = run_full_ml_training_and_evaluation(
                        run_benchmark=bool(params.get("run_benchmark", True)),
                        hdfs_client=self.hdfs,
                    )

                self._update_job(job_id, progress_message="Running batch Spark ML wallet scoring")
                scoring = ml_service.run_batch_scoring(network=network)

                records_processed = int(analytics.get("total_transactions", 0))
                result = {
                    "ingestion": ingestion_summary,
                    "analytics": analytics,
                    "wallet_aggregation": aggregation,
                    "ml_training": {
                        "best_algorithm": (training_summary.get("supervised") or {}).get("best_algorithm"),
                        "total_samples": (training_summary.get("supervised") or {}).get("total_samples"),
                    }
                    if training_summary
                    else None,
                    "batch_scoring": scoring,
                }

            duration = round(time.perf_counter() - started, 4)
            self._update_job(
                job_id,
                status="completed",
                progress_message="Completed successfully",
                records_processed=records_processed,
                duration_seconds=duration,
                result=result,
                completed_at=datetime.utcnow().isoformat() + "Z",
            )
            logger.info(
                f"Spark job {job_id} ({job_type}) completed in {duration}s "
                f"(records={records_processed})"
            )

        except Exception as exc:
            duration = round(time.perf_counter() - started, 4)
            logger.error(f"Spark job {job_id} ({job_type}) failed: {exc}", exc_info=True)
            self._update_job(
                job_id,
                status="failed",
                progress_message="Job failed",
                duration_seconds=duration,
                error_message=str(exc),
                completed_at=datetime.utcnow().isoformat() + "Z",
            )

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            rec = self._jobs.get(job_id)
            return dict(rec) if rec else None

    def list_jobs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._lock:
            items = sorted(
                self._jobs.values(),
                key=lambda j: j.get("created_at") or "",
                reverse=True,
            )[: max(1, min(limit, 100))]
            return [dict(item) for item in items]


_default_manager: Optional[SparkJobManager] = None


def get_job_manager() -> SparkJobManager:
    global _default_manager
    if _default_manager is None:
        _default_manager = SparkJobManager()
    return _default_manager
