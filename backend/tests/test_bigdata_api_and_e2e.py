"""API integration tests and end-to-end Attribution + Spark ML pipeline tests."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from jose import jwt

from src.api.main import app
from src.attribution import AttributionService
from src.bigdata.hdfs_client import HDFSClient
from src.bigdata.spark_session import get_spark_session
from src.blockchain.base import Transaction
from src.ml.model_evaluation import (
    load_genuine_harvested_eth_dataset,
    run_full_ml_training_and_evaluation,
)
from src.ml.model_registry import ModelRegistry
from src.utils.config import settings


def test_bigdata_api_endpoints_and_jwt_auth():
    client = TestClient(app)

    # 1. Status endpoint
    r = client.get("/api/v1/bigdata/status")
    assert r.status_code == 200
    body = r.json()
    assert "hdfs" in body and "spark" in body and "supported_networks" in body

    # 2. Invalid Bearer token is rejected even when AUTH_REQUIRED=False
    r_bad = client.get(
        "/api/v1/bigdata/status",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert r_bad.status_code == 401

    # 3. Valid Bearer token succeeds and authenticates caller
    token = jwt.encode(
        {"sub": "lead_investigator", "role": "investigator"},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    r_ok = client.get(
        "/api/v1/bigdata/status",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["auth"]["username"] == "lead_investigator"
    assert r_ok.json()["auth"]["authenticated"] is True

    # 4. Ingest endpoint rejects empty payload cleanly
    r_empty = client.post("/api/v1/bigdata/ingest", json={})
    assert r_empty.status_code == 400

    # 5. Async Spark job submission returns immediately without blocking
    r_job = client.post(
        "/api/v1/bigdata/jobs/analyze",
        json={"job_type": "transaction_analytics"},
    )
    assert r_job.status_code == 200
    job_id = r_job.json()["job_id"]
    assert r_job.json()["status"] == "queued"

    # Poll until job finishes (bounded timeout)
    final_status = None
    for _ in range(40):
        poll = client.get(f"/api/v1/bigdata/jobs/{job_id}")
        assert poll.status_code == 200
        final_status = poll.json()["status"]
        if final_status in ("completed", "failed"):
            break
        time.sleep(0.5)
    assert final_status == "completed"

    # 6. Analytics, anomalies, classifications, clusters, evaluation endpoints respond cleanly
    assert client.get("/api/v1/bigdata/analytics").status_code == 200
    assert client.get("/api/v1/bigdata/anomalies").status_code == 200
    assert client.get("/api/v1/bigdata/classifications").status_code == 200
    assert client.get("/api/v1/bigdata/clusters").status_code == 200
    assert client.get("/api/v1/bigdata/evaluation").status_code == 200


def test_e2e_attribution_engine_separates_ml_from_vasp_confidence(tmp_path, monkeypatch):
    """End-to-end test: transactions -> Spark feature extraction -> Spark ML scoring
    -> AttributionService enrichment, verifying ML anomaly score NEVER alters or
    establishes VASP attribution ownership/confidence.
    """
    hdfs = HDFSClient(
        webhdfs_url="http://127.0.0.1:19999",
        local_fallback_dir=str(tmp_path / "e2e_hdfs"),
        allow_local_fallback=True,
        timeout_seconds=1,
    )
    spark = get_spark_session()
    registry = ModelRegistry(model_dir=str(tmp_path / "e2e_models"), hdfs_client=hdfs)

    # Train models into isolated temp registry
    df, prov = load_genuine_harvested_eth_dataset(spark_session=spark)
    run_full_ml_training_and_evaluation(
        labelled_df=df,
        dataset_provenance=prov,
        run_benchmark=False,
        hdfs_client=hdfs,
        spark_session=spark,
        registry=registry,
    )

    monkeypatch.setattr(settings, "BIGDATA_ML_MODEL_DIR", str(tmp_path / "e2e_models"))
    monkeypatch.setattr(settings, "BIGDATA_LOCAL_FALLBACK_DIR", str(tmp_path / "e2e_hdfs"))

    # Mock DB session returning empty sanctions list
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.all.return_value = []

    service = AttributionService(mock_db)
    target_wallet = "0x" + "9" * 40
    peer_wallet = "0x" + "8" * 40
    txs = [
        Transaction(
            tx_hash=f"0x{i:064x}",
            from_address=target_wallet if i % 2 == 0 else peer_wallet,
            to_address=peer_wallet if i % 2 == 0 else target_wallet,
            value=12.5 + i,
            timestamp=datetime(2026, 10, 5, i % 24, 15, 0, tzinfo=timezone.utc),
            block_number=20_100_000 + i,
            fee=0.002,
            confirmations=10,
            status="success",
            asset="ETH",
        )
        for i in range(1, 10)
    ]

    # Case A: No VASP attribution found -> ML anomaly score must NOT create VASP ownership
    enriched_no_vasp = service.enrich_with_spark_ml(
        wallet_address=target_wallet,
        chain="ethereum",
        transactions=txs,
        graph={"node_count": 2, "edge_count": 9},
        attribution=None,
        ingest_to_hdfs=False,
    )
    assert enriched_no_vasp["available"] is True
    assert enriched_no_vasp["anomaly_detection"]["anomaly_score"] is not None
    assert enriched_no_vasp["classification"]["predicted_category"] in (
        "Normal",
        "Suspicious",
        "High Risk",
    )
    assert enriched_no_vasp["clustering"]["cluster_id"] is not None
    assert enriched_no_vasp["graph_vasp_context"]["vasp_attributed"] is False
    assert enriched_no_vasp["graph_vasp_context"]["vasp_name"] is None
    assert enriched_no_vasp["graph_vasp_context"]["vasp_attribution_confidence"] is None

    # Case B: VASP attribution exists -> VASP confidence stays verbatim and separate from anomaly score
    vasp_attr = {"vasp_name": "Binance", "confidence_score": 88.5, "hops": 1}
    enriched_with_vasp = service.enrich_with_spark_ml(
        wallet_address=target_wallet,
        chain="ethereum",
        transactions=txs,
        graph={"node_count": 2, "edge_count": 9},
        attribution=vasp_attr,
        ingest_to_hdfs=False,
    )
    assert enriched_with_vasp["graph_vasp_context"]["vasp_attributed"] is True
    assert enriched_with_vasp["graph_vasp_context"]["vasp_attribution_confidence"] == 88.5
