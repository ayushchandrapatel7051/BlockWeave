"""
Analysis API endpoints for wallet analysis and VASP attribution.
POST /analyze returns immediately; the analysis runs as a background
task and the client polls GET /analysis/{id} for progress.
"""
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
from src.utils.logger import logger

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
        if status in ("success", "no_attribution", "no_vasps"):
            try:
                risk_scorer = RiskScorer(db)
                api = BlockchainFactory.create(chain)
                transactions = await api.get_transactions(wallet_address, limit=100)
                result["risk_assessment"] = risk_scorer.calculate_risk_score(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions
                )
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
            analysis.deposit_address = attribution.get("deposit_address")
            analysis.graph_data = result.get("graph")
            analysis.wallet_balance = wallet_info.get("balance")
            analysis.tx_count = wallet_info.get("tx_count")
            analysis.risk_score = risk.get("risk_score")
            analysis.risk_level = risk.get("risk_level")
            analysis.risk_factors = risk.get("risk_factors")
            analysis.completed_at = datetime.utcnow()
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
            analysis.error_message = result.get("message")
            analysis.completed_at = datetime.utcnow()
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
                failed.completed_at = datetime.utcnow()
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

        # Validate address format
        if request.chain:
            api = BlockchainFactory.create(request.chain)
            if not api.validate_address(request.wallet_address):
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid address format for {request.chain}"
                )
        else:
            chain = BlockchainFactory.detect_chain(request.wallet_address)
            if not chain:
                raise HTTPException(
                    status_code=400,
                    detail="Could not detect blockchain from address format. Please specify chain explicitly."
                )
            request.chain = chain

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
                "first_seen": analysis.first_seen.isoformat() if analysis.first_seen else None,
                "last_active": analysis.last_active.isoformat() if analysis.last_active else None,
            },
            "graph": graph,
            "attribution": {
                "vasp_name": analysis.vasp_name,
                "vasp_type": analysis.vasp_type,
                "confidence_score": float(analysis.confidence_score) if analysis.confidence_score else 0.0,
                "confidence_level": "high" if (analysis.confidence_score or 0) >= 75 else "medium",
                "hops": analysis.hops or 0,
                "direction": (graph or {}).get("attribution_direction") or "outgoing",
                "path": analysis.transaction_path or [analysis.wallet_address],
                "deposit_address": analysis.deposit_address,
                "total_value_traced": 0.0,  # TODO: calculate from path
            } if analysis.vasp_name else None,
            "risk_assessment": {
                "risk_score": analysis.risk_score or 0,
                "risk_level": analysis.risk_level or "unknown",
                "risk_factors": analysis.risk_factors or [],
                "factor_count": len(analysis.risk_factors) if analysis.risk_factors else 0,
                "description": f"{analysis.risk_level or 'Unknown'} risk level",
            } if analysis.risk_score is not None else None,
            "confidence_factors": {},
            "alternative_matches": [],
            "analysis_time": (analysis.completed_at - analysis.created_at).total_seconds() if analysis.completed_at else 0.0,
            "timestamp": analysis.created_at.isoformat(),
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
    Get list of supported blockchain networks.
    """
    return {
        "chains": BlockchainFactory.supported_chains(),
        "count": len(BlockchainFactory.supported_chains())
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
            "first_seen": wallet_info.first_seen.isoformat() if wallet_info.first_seen else None,
            "last_active": wallet_info.last_active.isoformat() if wallet_info.last_active else None
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting wallet info: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve wallet info: {str(e)}"
        )
