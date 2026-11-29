"""
FastAPI routes for Hadoop HDFS, Apache Spark distributed analytics, and Spark MLlib intelligence.

All long-running Spark analytics, feature extraction, model training, and
benchmark jobs execute asynchronously via `SparkJobManager` so HTTP requests
return immediately without blocking.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.api.auth import AuthContext, get_auth_context
from src.attribution import AttributionService
from src.bigdata.feature_extractor import SparkFeatureExtractor
from src.bigdata.hdfs_client import get_hdfs_client
from src.bigdata.job_manager import VALID_JOB_TYPES, get_job_manager
from src.bigdata.jobs.transaction_analytics import (
    ANALYTICS_SUMMARY_PATH,
    run_transaction_analytics_job,
)
from src.bigdata.spark_session import get_spark_status
from src.bigdata.transaction_processor import (
    RAW_TRANSACTIONS_PARQUET_PATH,
    SUPPORTED_NETWORKS,
    TransactionProcessor,
    validate_blockchain_address,
)
from src.database.session import get_db
from src.ml.model_registry import ModelRegistry
from src.ml.prediction_service import WalletMLPredictionService
from src.utils.config import settings
from src.utils.logger import logger

router = APIRouter(prefix="/bigdata")


# ----------------------------------------------------------------------
# Request schemas
# ----------------------------------------------------------------------
class StartJobRequest(BaseModel):
    job_type: str = Field(
        default="full_pipeline",
        description=f"One of: {', '.join(sorted(VALID_JOB_TYPES))}",
    )
    network: Optional[str] = Field(
        default=None,
        description="Optional blockchain network filter (ethereum, bitcoin, tron, bnb, polygon)",
    )
    wallet_address: Optional[str] = Field(
        default=None,
        description="Optional wallet address to fetch live transactions for before running Spark job",
    )
    ingest_sample_dataset: bool = Field(
        default=False,
        description="If true, incrementally ingest the local sample multi-chain transaction dataset",
    )
    retrain_models: bool = Field(
        default=False,
        description="Force retraining Spark MLlib models during full_pipeline",
    )
    run_benchmark: bool = Field(
        default=True,
        description="Run Python vs Spark processing benchmark during ml_training",
    )
    dataset_sizes: Optional[List[int]] = Field(
        default=None,
        description="Optional transaction counts for benchmark job (e.g. [1000, 5000, 15000])",
    )


class TransactionRecordInput(BaseModel):
    tx_hash: str
    network: str
    sender_address: str
    receiver_address: str
    amount: float = Field(..., ge=0.0)
    timestamp: Any
    fee: float = Field(default=0.0, ge=0.0)
    block_number: int = Field(default=0, ge=0)
    asset: Optional[str] = None


class IngestTransactionsRequest(BaseModel):
    transactions: Optional[List[TransactionRecordInput]] = None
    wallet_address: Optional[str] = None
    network: Optional[str] = Field(default="ethereum")
    ingest_sample_dataset: bool = Field(default=False)
    limit: int = Field(default=200, ge=1, le=2000)


# ----------------------------------------------------------------------
# Cluster & storage status
# ----------------------------------------------------------------------
@router.get("/status")
async def get_bigdata_status(auth: AuthContext = Depends(get_auth_context)):
    """Return honest Hadoop HDFS connectivity, Spark status, storage stats, and registered models."""
    hdfs = get_hdfs_client()
    hdfs_status = hdfs.get_status(force_refresh=True)
    storage_stats = hdfs.get_directory_stats(RAW_TRANSACTIONS_PARQUET_PATH)
    spark_status = get_spark_status(initialize=False)
    registry = ModelRegistry(hdfs_client=hdfs)

    return {
        "hdfs": hdfs_status,
        "storage": {
            "raw_transactions_bytes": storage_stats.total_bytes,
            "raw_transactions_files": storage_stats.file_count,
            "storage_backend": storage_stats.storage_backend,
        },
        "spark": spark_status,
        "models": registry.list_models(),
        "supported_networks": sorted(SUPPORTED_NETWORKS),
        "auth": {
            "username": auth.username,
            "role": auth.role,
            "authenticated": auth.authenticated,
        },
    }


# ----------------------------------------------------------------------
# Asynchronous Spark job endpoints
# ----------------------------------------------------------------------
@router.post("/jobs/analyze")
async def start_distributed_job(
    request: StartJobRequest,
    auth: AuthContext = Depends(get_auth_context),
):
    """Start a distributed Spark analytics, feature extraction, or ML training job asynchronously."""
    if request.job_type not in VALID_JOB_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid job_type '{request.job_type}'. Valid types: {sorted(VALID_JOB_TYPES)}",
        )

    if request.network and request.network.lower() not in SUPPORTED_NETWORKS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported network '{request.network}'. Supported: {sorted(SUPPORTED_NETWORKS)}",
        )

    if request.wallet_address:
        net = (request.network or "ethereum").lower()
        if not validate_blockchain_address(request.wallet_address, net):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {net} wallet address format: {request.wallet_address}",
            )

    manager = get_job_manager()
    params: Dict[str, Any] = {
        "wallet_address": request.wallet_address,
        "ingest_sample_dataset": request.ingest_sample_dataset,
        "retrain_models": request.retrain_models,
        "run_benchmark": request.run_benchmark,
    }
    if request.dataset_sizes:
        params["dataset_sizes"] = [max(100, min(int(s), 100_000)) for s in request.dataset_sizes]

    job = manager.submit_job(
        job_type=request.job_type,
        network=request.network,
        parameters=params,
        submitted_by=auth.username,
    )
    return {
        "job_id": job["job_id"],
        "job_type": job["job_type"],
        "status": job["status"],
        "message": f"Job queued — poll GET /api/v1/bigdata/jobs/{job['job_id']} for execution status",
    }


@router.get("/jobs")
async def list_spark_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    auth: AuthContext = Depends(get_auth_context),
):
    """List recent asynchronous Spark and ML jobs."""
    jobs = get_job_manager().list_jobs(limit=limit)
    return {"jobs": jobs, "count": len(jobs)}


@router.get("/jobs/{job_id}")
async def get_spark_job_status(
    job_id: str,
    auth: AuthContext = Depends(get_auth_context),
):
    """Check execution status and result payload for a Spark job."""
    job = get_job_manager().get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    return job


# ----------------------------------------------------------------------
# Incremental transaction ingestion
# ----------------------------------------------------------------------
@router.post("/ingest")
async def ingest_transactions(
    request: IngestTransactionsRequest,
    auth: AuthContext = Depends(get_auth_context),
):
    """Incrementally ingest validated blockchain transactions into HDFS Parquet."""
    processor = TransactionProcessor()

    if request.ingest_sample_dataset:
        from src.bigdata.job_manager import _find_sample_transactions_file

        sample_file = _find_sample_transactions_file()
        if sample_file is None:
            raise HTTPException(status_code=404, detail="Sample transactions dataset not found.")
        return await asyncio.to_thread(
            processor.ingest_from_parquet_or_json_file,
            str(sample_file),
            request.network,
            "sample_transactions_jsonl",
        )

    if request.wallet_address:
        net = (request.network or "ethereum").lower()
        if net not in SUPPORTED_NETWORKS:
            raise HTTPException(status_code=400, detail=f"Unsupported network: {net}")
        if not validate_blockchain_address(request.wallet_address, net):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid {net} wallet address format.",
            )
        return await processor.collect_from_blockchain_api(
            wallet_address=request.wallet_address,
            chain=net,
            limit=request.limit,
        )

    if request.transactions:
        raw_dicts = [t.model_dump() for t in request.transactions]
        return await asyncio.to_thread(
            processor.ingest_transactions,
            raw_dicts,
            request.network,
            f"api_ingest:{auth.username}",
        )

    raise HTTPException(
        status_code=400,
        detail="Provide `transactions`, `wallet_address`, or set `ingest_sample_dataset=true`.",
    )


# ----------------------------------------------------------------------
# Distributed Transaction Analytics
# ----------------------------------------------------------------------
@router.get("/analytics")
async def get_transaction_analytics(
    network: Optional[str] = Query(default=None),
    refresh: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve distributed transaction analytics summary and dataset growth metrics."""
    hdfs = get_hdfs_client()
    if not refresh and not network and hdfs.exists(ANALYTICS_SUMMARY_PATH):
        try:
            summary = hdfs.read_json(ANALYTICS_SUMMARY_PATH)
            return summary
        except Exception as exc:
            logger.warning(f"Cached analytics summary unreadable, recomputing: {exc}")

    return await asyncio.to_thread(run_transaction_analytics_job, network, hdfs)


# ----------------------------------------------------------------------
# Wallet Behavioural Features & Integrated ML Intelligence
# ----------------------------------------------------------------------
@router.get("/wallets/{wallet_address}/features")
async def get_wallet_behavioural_features(
    wallet_address: str,
    network: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve Spark-extracted wallet-level behavioural features."""
    if network and not validate_blockchain_address(wallet_address, network):
        raise HTTPException(
            status_code=400, detail=f"Invalid {network} address format: {wallet_address}"
        )

    extractor = SparkFeatureExtractor()
    features = await asyncio.to_thread(
        extractor.get_wallet_features, wallet_address, network
    )
    if features is None:
        raise HTTPException(
            status_code=404,
            detail="No Spark behavioural features found for this wallet. Run wallet aggregation or ingest transactions first.",
        )
    return {
        "wallet_address": wallet_address,
        "network": features.get("network") or network,
        "features": features,
    }


@router.get("/wallets/{wallet_address}/intelligence")
async def get_wallet_ml_intelligence(
    wallet_address: str,
    network: str = Query(default="ethereum"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve combined Spark ML wallet intelligence alongside separate VASP/Neo4j context."""
    net = network.strip().lower()
    if net not in SUPPORTED_NETWORKS:
        raise HTTPException(status_code=400, detail=f"Unsupported network: {net}")
    if not validate_blockchain_address(wallet_address, net):
        raise HTTPException(
            status_code=400, detail=f"Invalid {net} address format: {wallet_address}"
        )

    service = AttributionService(db)
    # Check if an existing completed VASP analysis exists for this wallet
    existing_attribution = None
    existing_graph = None
    try:
        from src.models import Analysis

        prev = (
            db.query(Analysis)
            .filter(
                Analysis.wallet_address.ilike(wallet_address),
                Analysis.chain == net,
                Analysis.status == "completed",
            )
            .order_by(Analysis.created_at.desc())
            .first()
        )
        if prev:
            existing_graph = prev.graph_data
            if prev.vasp_name:
                existing_attribution = {
                    "vasp_name": prev.vasp_name,
                    "vasp_type": prev.vasp_type,
                    "confidence_score": float(prev.confidence_score)
                    if prev.confidence_score is not None
                    else None,
                    "hops": prev.hops,
                }
    except Exception as exc:
        logger.debug(f"Could not query prior Analysis record: {exc}")

    intel = await asyncio.to_thread(
        service.enrich_with_spark_ml,
        wallet_address,
        net,
        None,
        existing_graph,
        existing_attribution,
        False,
    )
    return intel


# ----------------------------------------------------------------------
# Anomaly Detection, Classification, Clustering & Evaluation Endpoints
# ----------------------------------------------------------------------
@router.get("/anomalies")
async def get_anomaly_results(
    network: Optional[str] = Query(default=None),
    only_anomalous: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=500),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve Spark MLlib wallet anomaly detection results."""
    svc = WalletMLPredictionService()
    items = await asyncio.to_thread(
        svc.list_anomalies, network, only_anomalous, limit
    )
    meta = svc.registry.get_latest_metadata("anomaly_detection")
    return {
        "algorithm": meta.get("algorithm") if meta else "spark_mllib_kmeans_distance",
        "model_version": meta.get("version") if meta else None,
        "count": len(items),
        "wallets": items,
    }


@router.get("/classifications")
async def get_wallet_classifications(
    network: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve supervised Spark MLlib wallet classifications."""
    svc = WalletMLPredictionService()
    items = await asyncio.to_thread(
        svc.list_classifications, network, category, limit
    )
    meta = svc.registry.get_latest_metadata("wallet_classification")
    return {
        "algorithm": meta.get("algorithm") if meta else None,
        "model_version": meta.get("version") if meta else None,
        "count": len(items),
        "wallets": items,
    }


@router.get("/clusters")
async def get_wallet_clusters(
    network: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve Spark MLlib K-Means behavioural wallet clusters."""
    svc = WalletMLPredictionService()
    return await asyncio.to_thread(svc.get_clusters_summary, network)


@router.get("/evaluation")
async def get_model_evaluation_metrics(
    auth: AuthContext = Depends(get_auth_context),
):
    """Retrieve measured ML evaluation metrics, confusion matrix, ROC curves, and Python vs Spark benchmarks."""
    svc = WalletMLPredictionService()
    report = svc.get_latest_evaluation_report()
    if report is None:
        return {
            "available": False,
            "message": (
                "No ML evaluation report has been generated yet. Trigger an "
                "`ml_training` or `full_pipeline` job via POST /api/v1/bigdata/jobs/analyze."
            ),
        }
    return {"available": True, **report}


@router.get("/charts/{chart_name}")
async def get_evaluation_chart(
    chart_name: str,
    auth: AuthContext = Depends(get_auth_context),
):
    """Serve a generated Matplotlib evaluation/benchmark PNG chart."""
    allowed = {
        "model_comparison.png",
        "roc_curves.png",
        "confusion_matrix.png",
        "spark_vs_python_benchmark.png",
    }
    if chart_name not in allowed:
        raise HTTPException(status_code=404, detail="Unknown chart name")
    chart_path = Path(settings.BIGDATA_REPORTS_DIR).resolve() / chart_name
    if not chart_path.exists():
        raise HTTPException(status_code=404, detail="Chart not generated yet")
    return FileResponse(str(chart_path), media_type="image/png")
