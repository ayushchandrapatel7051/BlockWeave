"""
Analysis API endpoints for wallet analysis and VASP attribution.
POST /analyze returns immediately; the analysis runs as a background
task and the client polls GET /analysis/{id} for progress.
"""
import asyncio
import uuid
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.database.session import get_db, SessionLocal
from src.attribution import AttributionService
from src.risk.scoring import RiskScorer
from src.blockchain import BlockchainFactory
from src.utils.config import settings
from src.utils.logger import logger
from src.utils.time_utils import format_utc_display, format_utc_iso, utc_now

router = APIRouter()


# Request/Response Models
class AnalysisRequest(BaseModel):
    """Request model for wallet analysis."""
    wallet_address: str = Field(..., description="Cryptocurrency wallet address")
    chain: Optional[str] = Field(None, description="Blockchain name (auto-detected if not provided)")
    max_depth: Optional[int] = Field(5, ge=1, le=10, description="Maximum transaction depth to trace")
    case_id: Optional[str] = Field(None, description="Optional case ID to link analysis")


class AnalysisResponse(BaseModel):
    """Response model for analysis submission."""
    analysis_id: str
    status: str
    message: Optional[str] = None


def _risk_assessment_block(analysis) -> Optional[dict]:
    """Build the client-facing risk assessment.

    The compact columns (risk_score / risk_level / risk_factors) are always
    the source of truth for the summary fields, so older analyses that
    predate the JSON column still render correctly. When the full assessment
    is available its additional context — model provenance, the additive
    score breakdown, behavioral attributions, evidence quality — is merged
    in alongside.
    """
    if analysis.risk_score is None:
        return None

    block = {
        "risk_score": analysis.risk_score or 0,
        "risk_level": analysis.risk_level or "unknown",
        "risk_factors": analysis.risk_factors or [],
        "factor_count": len(analysis.risk_factors) if analysis.risk_factors else 0,
        "description": f"{analysis.risk_level or 'Unknown'} risk level",
    }

    detail = analysis.risk_assessment or {}
    if isinstance(detail, dict):
        for key in (
            "description",
            "timestamp",
            "ml_anomaly_score",
            "supervised_risk_probability",
            "supervised_model_available",
            "supervised_probability_reliable",
            "ml_in_training_set",
            "known_risk_match",
            "known_risk_evidence",
            "behavioral_findings",
            "behavioral_attributions",
            "evidence_quality",
            "data_completeness",
            "graph_features",
            "hop2_exposure",
            "model_card",
            "score_breakdown",
        ):
            if key in detail:
                block[key] = detail[key]
        # The stored description is the risk engine's own wording; fall back
        # to the level-derived one when it is absent.
        block.setdefault("description", f"{analysis.risk_level or 'Unknown'} risk level")

    return block


async def run_analysis_task(
    analysis_id: str,
    wallet_address: str,
    chain: str,
    max_depth: int
):
    """
    Background task: run the full wallet analysis and persist the result.

    Uses its own DB session, independent of the request that scheduled it.
    """
    db = SessionLocal()
    try:
        from src.models import Analysis

        analysis = db.query(Analysis).filter(Analysis.id == uuid.UUID(analysis_id)).first()
        if not analysis:
            logger.error(f"Analysis record not found for background task: {analysis_id}")
            return

        attribution_service = AttributionService(db)
        result = await attribution_service.analyze_wallet(
            wallet_address=wallet_address,
            chain=chain,
            max_depth=max_depth
        )

        status = result.get("status")
        wallet_info = result.get("wallet_info") or {}

        # Risk scoring is best-effort and applies to every completed
        # analysis — don't fail the analysis over it
        trace_context = result.pop("_trace_context", None) or {}
        if status in ("success", "no_attribution", "no_vasps"):
            try:
                risk_scorer = RiskScorer(db)
                transactions = trace_context.get("root_transactions")
                if not transactions:
                    api = BlockchainFactory.create(chain)
                    if chain == "ethereum" and hasattr(api, "get_full_history"):
                        transactions = await api.get_full_history(
                            wallet_address,
                            tx_limit=1000,
                            internal_limit=500,
                            erc20_limit=500,
                        )
                    else:
                        transactions = await api.get_transactions(wallet_address, limit=100)

                # Derive first_seen / last_active from full transaction history
                ts_list = [tx.timestamp for tx in (transactions or []) if tx.timestamp]
                if ts_list:
                    analysis.first_seen = min(ts_list)
                    analysis.last_active = max(ts_list)

                graph_obj = result.get("graph") or {}
                hop_map = trace_context.get("hop_map") or {
                    n["address"].lower(): int(n.get("depth", 1))
                    for n in (graph_obj.get("nodes") or [])
                    if n.get("address")
                }
                connected_addresses = [
                    addr for addr, hop in hop_map.items()
                    if hop == 1 and addr != wallet_address.lower()
                ]

                hop2_exposure = None
                if settings.RISK_HOP2_SCAN_ENABLED and chain == "ethereum" and transactions:
                    try:
                        from src.risk.hop2_scanner import Hop2ExposureScanner

                        hop2_scanner = Hop2ExposureScanner(db)
                        hop2_exposure = await hop2_scanner.scan_wallet_hop2_exposure(
                            wallet_address=wallet_address,
                            chain=chain,
                            transactions=transactions,
                            hop1_exclude=connected_addresses,
                        )
                    except Exception as hop2_err:
                        logger.warning(f"Hop-2 exposure scan failed for {wallet_address}: {hop2_err}")

                risk_assessment = risk_scorer.calculate_risk_score(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions,
                    connected_addresses=connected_addresses,
                    hop_map=hop_map,
                    wallet_balance=wallet_info.get("balance"),
                    hop2_exposure=hop2_exposure,
                )
                result["risk_assessment"] = risk_assessment

                # Spark Big Data & ML enrichment (best-effort, offloaded to worker thread;
                # kept strictly separate from VASP attribution confidence).
                if settings.ENABLE_ML_PATTERNS and transactions:
                    try:
                        spark_ml_intel = await asyncio.to_thread(
                            attribution_service.enrich_with_spark_ml,
                            wallet_address,
                            chain,
                            transactions,
                            graph_obj,
                            result.get("attribution"),
                            True,
                        )
                        result["risk_assessment"]["spark_ml_intelligence"] = spark_ml_intel
                    except Exception as spark_ml_err:
                        logger.warning(
                            f"Spark ML enrichment skipped for {wallet_address}: {spark_ml_err}"
                        )

                # Stamp accurate root risk score & known threat metadata onto
                # the root graph node so the UI tooltip never falls back to 0.
                if isinstance(graph_obj, dict) and isinstance(graph_obj.get("nodes"), list):
                    ev = risk_assessment.get("known_risk_evidence") or {}
                    for node in graph_obj["nodes"]:
                        if node.get("type") == "root" or (node.get("id") or "").lower() == wallet_address.lower():
                            node["risk_score"] = risk_assessment.get("risk_score", 0)
                            node["balance"] = wallet_info.get("balance")
                            if ev.get("matched"):
                                node["is_sanctioned"] = True
                                node["entity_name"] = ev.get("entity_name") or node.get("entity_name")
                                node["sanction_type"] = ev.get("sanction_type")
            except Exception as risk_err:
                logger.warning(f"Risk scoring failed for {wallet_address}: {risk_err}")

        if status == "success":
            attribution = result.get("attribution") or {}
            risk = result.get("risk_assessment") or {}

            analysis.status = "completed"
            analysis.vasp_name = attribution.get("vasp_name")
            analysis.vasp_type = attribution.get("vasp_type")
            analysis.confidence_score = attribution.get("confidence_score")
            analysis.hops = attribution.get("hops")
            analysis.transaction_path = attribution.get("path")
            analysis.deposit_address = attribution.get("vasp_address") or attribution.get("deposit_address")
            analysis.graph_data = result.get("graph")
            analysis.wallet_balance = wallet_info.get("balance")
            analysis.tx_count = wallet_info.get("tx_count")
            analysis.risk_score = risk.get("risk_score")
            analysis.risk_level = risk.get("risk_level")
            analysis.risk_factors = risk.get("risk_factors")
            analysis.risk_assessment = risk or None
            analysis.completed_at = utc_now()
            logger.info(f"Analysis {analysis_id} completed: {attribution.get('vasp_name')}")
        elif status in ("no_attribution", "no_vasps"):
            # Legitimate "nothing found" — not an error. The explored
            # transaction graph is still persisted and returned.
            risk = result.get("risk_assessment") or {}
            analysis.status = "completed"
            analysis.graph_data = result.get("graph")
            analysis.wallet_balance = wallet_info.get("balance")
            analysis.tx_count = wallet_info.get("tx_count")
            analysis.risk_score = risk.get("risk_score")
            analysis.risk_level = risk.get("risk_level")
            analysis.risk_factors = risk.get("risk_factors")
            analysis.risk_assessment = risk or None
            analysis.error_message = result.get("message")
            analysis.completed_at = utc_now()
            logger.info(f"Analysis {analysis_id} completed with no attribution")
        else:
            analysis.status = "failed"
            analysis.error_message = result.get("error") or result.get("message") or "Analysis failed"
            logger.error(f"Analysis {analysis_id} failed: {analysis.error_message}")

        db.commit()

    except Exception as e:
        logger.error(f"Background analysis task crashed: {e}", exc_info=True)
        db.rollback()
        try:
            from src.models import Analysis
            failed = db.query(Analysis).filter(Analysis.id == uuid.UUID(analysis_id)).first()
            if failed:
                failed.status = "failed"
                failed.error_message = str(e)
                failed.completed_at = utc_now()
                db.commit()
        except Exception as cleanup_err:
            logger.error(f"Failed to mark analysis {analysis_id} as failed: {cleanup_err}")
    finally:
        db.close()


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_wallet(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Submit a wallet address for analysis.

    Validates the address, creates a processing record, and schedules the
    heavy trace as a background task. Returns immediately with an
    analysis_id the client can poll via GET /analysis/{analysis_id}.
    """
    try:
        logger.info(f"Analysis request received: {request.wallet_address}")

        # Ethereum-mainnet-only focus: enforce valid 0x Ethereum address
        target_chain = (request.chain or "ethereum").strip().lower()
        if target_chain != "ethereum":
            raise HTTPException(
                status_code=400,
                detail="This instance is configured for Ethereum mainnet only. Please provide a valid 0x Ethereum address."
            )

        api = BlockchainFactory.create("ethereum")
        if not api.validate_address(request.wallet_address):
            raise HTTPException(
                status_code=400,
                detail="Invalid Ethereum address format (expected 0x followed by 40 hex characters)."
            )
        request.chain = "ethereum"

        # Create analysis record
        from src.models import Analysis
        analysis = Analysis(
            id=uuid.uuid4(),
            wallet_address=request.wallet_address,
            chain=request.chain,
            status="processing",
            user_id=None,  # No auth in MVP
            case_id=uuid.UUID(request.case_id) if request.case_id else None,
        )
        db.add(analysis)
        db.commit()

        # Run the heavy work in the background after the response is sent
        background_tasks.add_task(
            run_analysis_task,
            str(analysis.id),
            request.wallet_address,
            request.chain,
            request.max_depth or 5
        )

        return {
            "analysis_id": str(analysis.id),
            "status": "processing",
            "message": "Analysis started — poll GET /api/v1/analysis/{analysis_id} for results"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error scheduling wallet analysis: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to start analysis: {str(e)}"
        )


@router.get("/analysis/{analysis_id}")
async def get_analysis_result(
    analysis_id: str,
    db: Session = Depends(get_db)
):
    """
    Retrieve analysis results by ID.

    Returns:
    - {"status": "processing"} while the background task is running
    - {"status": "failed", "error": ...} if the analysis failed
    - Full result payload when completed
    """
    try:
        from src.models import Analysis

        try:
            analysis_uuid = uuid.UUID(analysis_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid analysis ID format")

        analysis = db.query(Analysis).filter(Analysis.id == analysis_uuid).first()

        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")

        if analysis.status == "processing":
            return {"status": "processing", "analysis_id": analysis_id}

        if analysis.status == "failed":
            return {
                "status": "failed",
                "analysis_id": analysis_id,
                "wallet_address": analysis.wallet_address,
                "chain": analysis.chain,
                "error": analysis.error_message or "Analysis failed"
            }

        # Transaction graph. Served from the persisted graph_data; for
        # analyses stored before graph_data existed, fall back to the
        # Neo4j graph database (best-effort).
        graph = analysis.graph_data
        if not graph:
            try:
                from src.graph.store import get_graph_store
                graph = get_graph_store().get_graph(analysis.wallet_address, analysis.chain)
            except Exception as graph_err:
                logger.warning(f"Neo4j graph fallback failed for {analysis_id}: {graph_err}")

        return {
            "status": analysis.status,
            "analysis_id": analysis_id,
            "wallet_address": analysis.wallet_address,
            "chain": analysis.chain,
            "wallet_info": {
                "address": analysis.wallet_address,
                "chain": analysis.chain,
                "balance": float(analysis.wallet_balance) if analysis.wallet_balance else 0.0,
                "tx_count": analysis.tx_count or 0,
                "first_seen": format_utc_iso(analysis.first_seen),
                "last_active": format_utc_iso(analysis.last_active),
                "first_seen_utc": format_utc_display(analysis.first_seen),
                "last_active_utc": format_utc_display(analysis.last_active),
            },
            "graph": graph,
            "attribution": {
                "vasp_name": analysis.vasp_name,
                "vasp_type": analysis.vasp_type,
                "vasp_address": analysis.deposit_address,
                "confidence_score": float(analysis.confidence_score) if analysis.confidence_score else 0.0,
                "confidence_level": (
                    "very_high" if (analysis.confidence_score or 0) >= 90
                    else "high" if (analysis.confidence_score or 0) >= 75
                    else "medium" if (analysis.confidence_score or 0) >= 60
                    else "low"
                ),
                "hops": analysis.hops or 0,
                "direction": (graph or {}).get("attribution_direction") or "outgoing",
                "path": analysis.transaction_path or [analysis.wallet_address],
                "deposit_address": analysis.deposit_address,  # Deprecated alias for vasp_address
                "total_value_traced": float((graph or {}).get("total_value_traced") or 0.0),
            } if analysis.vasp_name else None,
            "risk_assessment": _risk_assessment_block(analysis),
            "ml_intelligence": (
                (analysis.risk_assessment or {}).get("spark_ml_intelligence")
                if isinstance(analysis.risk_assessment, dict)
                else None
            ),
            "confidence_factors": {},
            "alternative_matches": [],
            "analysis_time": (analysis.completed_at - analysis.created_at).total_seconds() if analysis.completed_at else 0.0,
            "timestamp": format_utc_iso(analysis.created_at),
            "timestamp_utc": format_utc_display(analysis.created_at),
            "completed_at": format_utc_iso(analysis.completed_at),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving analysis result: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve analysis: {str(e)}"
        )


@router.get("/supported-chains")
async def get_supported_chains():
    """
    Get list of active blockchain networks (Ethereum mainnet focused).
    """
    return {
        "chains": ["ethereum"],
        "count": 1,
    }


@router.post("/validate-address")
async def validate_address(
    address: str,
    chain: Optional[str] = None
):
    """
    Validate a cryptocurrency address format.

    If chain is not specified, attempts to auto-detect.
    """
    try:
        if chain:
            api = BlockchainFactory.create(chain)
            is_valid = api.validate_address(address)
            return {
                "valid": is_valid,
                "address": address,
                "chain": chain
            }
        else:
            detected_chain = BlockchainFactory.detect_chain(address)
            return {
                "valid": detected_chain is not None,
                "address": address,
                "chain": detected_chain,
                "message": "Chain auto-detected" if detected_chain else "Could not detect chain"
            }

    except Exception as e:
        logger.error(f"Error validating address: {e}")
        raise HTTPException(
            status_code=400,
            detail=f"Validation failed: {str(e)}"
        )


@router.get("/wallet/{chain}/{address}")
async def get_wallet_info(
    chain: str,
    address: str
):
    """
    Get basic wallet information without full analysis.

    Quick endpoint for balance and transaction count.
    """
    try:
        api = BlockchainFactory.create(chain)

        if not api.validate_address(address):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid address format for {chain}"
            )

        wallet_info = await api.get_wallet_info(address)

        return {
            "address": wallet_info.address,
            "chain": wallet_info.chain,
            "balance": round(wallet_info.balance, 8),
            "tx_count": wallet_info.tx_count,
            "first_seen": format_utc_iso(wallet_info.first_seen),
            "last_active": format_utc_iso(wallet_info.last_active),
            "first_seen_utc": format_utc_display(wallet_info.first_seen),
            "last_active_utc": format_utc_display(wallet_info.last_active),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting wallet info: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve wallet info: {str(e)}"
        )
