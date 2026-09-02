"""
Analysis API endpoints for wallet analysis and VASP attribution.
"""
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.database.session import get_db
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
    """Response model for analysis results."""
    analysis_id: str
    status: str
    message: Optional[str] = None


class AnalysisResultResponse(BaseModel):
    """Response model for analysis result details."""
    status: str
    wallet_address: str
    chain: str
    wallet_info: dict
    attribution: Optional[dict] = None
    risk_assessment: Optional[dict] = None
    confidence_factors: Optional[dict] = None
    alternative_matches: Optional[list] = None
    analysis_time: float
    timestamp: str


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_wallet(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Submit a wallet address for analysis.

    This endpoint initiates a comprehensive analysis including:
    - Wallet information retrieval
    - Transaction tracing
    - VASP attribution
    - Risk scoring

    Returns an analysis ID that can be used to retrieve results.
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
            # Try to detect chain
            chain = BlockchainFactory.detect_chain(request.wallet_address)
            if not chain:
                raise HTTPException(
                    status_code=400,
                    detail="Could not detect blockchain from address format. Please specify chain explicitly."
                )
            request.chain = chain

        # Create analysis record
        from src.models import Analysis
        import uuid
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
        db.refresh(analysis)

        # Run analysis synchronously (for MVP; move to Celery later)
        attribution_service = AttributionService(db)
        result = await attribution_service.analyze_wallet(
            wallet_address=request.wallet_address,
            chain=request.chain,
            max_depth=request.max_depth
        )

        # Add risk assessment
        if result.get("status") == "success":
            risk_scorer = RiskScorer(db)
            chain = result["chain"]
            api = BlockchainFactory.create(chain)
            transactions = await api.get_transactions(request.wallet_address, limit=100)

            risk_assessment = risk_scorer.calculate_risk_score(
                wallet_address=request.wallet_address,
                chain=chain,
                transactions=transactions
            )
            result["risk_assessment"] = risk_assessment

        # Update analysis record with results
        analysis.status = "completed" if result.get("status") == "success" else "failed"
        if result.get("status") == "success":
            analysis.vasp_name = result.get("attribution", {}).get("vasp_name")
            analysis.vasp_type = result.get("attribution", {}).get("vasp_type")
            analysis.confidence_score = result.get("attribution", {}).get("confidence_score")
            analysis.hops = result.get("attribution", {}).get("hops")
            analysis.transaction_path = result.get("attribution", {}).get("path")
            analysis.deposit_address = result.get("attribution", {}).get("deposit_address")
            analysis.wallet_balance = result.get("wallet_info", {}).get("balance")
            analysis.tx_count = result.get("wallet_info", {}).get("tx_count")
            analysis.risk_score = result.get("risk_assessment", {}).get("risk_score")
            analysis.risk_level = result.get("risk_assessment", {}).get("risk_level")
            analysis.risk_factors = result.get("risk_assessment", {}).get("risk_factors")
            analysis.completed_at = datetime.utcnow()
        else:
            analysis.error_message = result.get("error") or result.get("message")

        db.commit()

        return {
            "analysis_id": str(analysis.id),
            "status": "completed",
            "message": "Analysis completed successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in wallet analysis: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {str(e)}"
        )


@router.get("/analysis/{analysis_id}", response_model=AnalysisResultResponse)
async def get_analysis_result(
    analysis_id: str,
    db: Session = Depends(get_db)
):
    """
    Retrieve analysis results by ID.

    Returns complete analysis results including:
    - Wallet information
    - VASP attribution
    - Risk assessment
    - Confidence factors
    """
    try:
        from src.models import Analysis
        import uuid

        analysis = db.query(Analysis).filter(Analysis.id == uuid.UUID(analysis_id)).first()

        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")

        if analysis.status == "processing":
            raise HTTPException(status_code=202, detail="Analysis still in progress")

        if analysis.status == "failed":
            raise HTTPException(status_code=500, detail=f"Analysis failed: {analysis.error_message}")

        return {
            "status": analysis.status,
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
            "attribution": {
                "vasp_name": analysis.vasp_name,
                "vasp_type": analysis.vasp_type,
                "confidence_score": float(analysis.confidence_score) if analysis.confidence_score else 0.0,
                "confidence_level": "high" if (analysis.confidence_score or 0) >= 75 else "medium",
                "hops": analysis.hops or 0,
                "path": analysis.transaction_path or [],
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
            "confidence_factors": {},  # TODO: extract from analysis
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
