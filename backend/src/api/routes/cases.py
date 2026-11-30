"""
Case API endpoints.

Cases are created from a wallet analysis (the transaction-graph page):
the frontend submits the analysis ID, the wallet owner's name and the
selected timeframe; the backend snapshots the wallet/chain/VASP/risk data
from the analysis record and links the analysis to the new case so the
graph can be reopened later.
"""
import json
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.session import get_db
from src.models import Analysis, Case, User
from src.utils.logger import logger
from src.utils.time_utils import format_utc_display, format_utc_iso, utc_now

router = APIRouter()

CASE_STATUSES = {"open", "investigation", "closed"}
VALID_TIMEFRAMES = {"15d", "1mo", "1yr", "2yr", "all"}

DEFAULT_USER_USERNAME = "analyst"
DEFAULT_USER_EMAIL = "analyst@blockweave.local"


# Request/Response Models
class CaseCreateRequest(BaseModel):
    """Request model for creating a case from a wallet analysis."""
    analysis_id: str = Field(..., description="Analysis ID the case is created from")
    owner_name: str = Field(..., min_length=1, max_length=255, description="Name of the wallet owner")
    timeframe: Optional[str] = Field(None, description="Timeframe selected on the analysis (15d, 1mo, 1yr, 2yr, all)")


class CaseStatusUpdateRequest(BaseModel):
    """Request model for updating a case status."""
    status: str = Field(..., description="New status: open, investigation or closed")


def _get_default_user_id(db: Session) -> uuid.UUID:
    """
    No auth in the MVP — make sure a default analyst user exists and use
    it as the case creator (cases.created_by is NOT NULL with an FK to
    users, so a user row is required).
    """
    user = db.query(User).filter(User.username == DEFAULT_USER_USERNAME).first()
    if user:
        return user.id

    user = User(
        id=uuid.uuid4(),
        username=DEFAULT_USER_USERNAME,
        email=DEFAULT_USER_EMAIL,
        hashed_password="",
        role="analyst",
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent request created it first — reuse that row.
        db.rollback()
        user = db.query(User).filter(User.username == DEFAULT_USER_USERNAME).first()
        if not user:
            raise
    return user.id


def _next_case_number(db: Session) -> str:
    """Sequential case number like 2026-CR-0007, unique per year."""
    year = utc_now().year
    prefix = f"{year}-CR-"
    count = db.query(Case).filter(Case.case_number.like(f"{prefix}%")).count()
    for seq in range(count + 1, count + 100):
        candidate = f"{prefix}{seq:04d}"
        exists = db.query(Case.case_number).filter(Case.case_number == candidate).first()
        if not exists:
            return candidate
    raise HTTPException(status_code=500, detail="Could not allocate a case number")


def _risk_to_priority(risk_level: Optional[str]) -> str:
    return {"critical": "critical", "high": "high", "medium": "medium"}.get(risk_level or "", "low")


def _analysis_summary(analysis: Analysis) -> dict:
    graph = analysis.graph_data or {}
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    return {
        "analysis_id": str(analysis.id),
        "status": analysis.status,
        "chain": analysis.chain,
        "wallet_address": analysis.wallet_address,
        "vasp_name": analysis.vasp_name,
        "vasp_type": analysis.vasp_type,
        "confidence_score": float(analysis.confidence_score) if analysis.confidence_score is not None else None,
        "hops": analysis.hops,
        "vasp_address": analysis.deposit_address,
        "deposit_address": analysis.deposit_address,
        "transaction_path": analysis.transaction_path,
        "risk_score": analysis.risk_score,
        "risk_level": analysis.risk_level,
        "risk_factors": analysis.risk_factors,
        "wallet_balance": float(analysis.wallet_balance) if analysis.wallet_balance is not None else None,
        "tx_count": analysis.tx_count,
        "graph": {
            "node_count": len(nodes),
            "edge_count": len(edges),
        },
        "created_at": format_utc_iso(analysis.created_at),
        "completed_at": format_utc_iso(analysis.completed_at),
        "created_at_utc": format_utc_display(analysis.created_at),
        "completed_at_utc": format_utc_display(analysis.completed_at),
        "error_message": analysis.error_message,
    }


def _case_analysis(db: Session, case: Case) -> Optional[Analysis]:
    """The analysis this case was created from — primary ref first, then
    the most recent analysis linked to the case."""
    if case.primary_analysis_id:
        analysis = db.query(Analysis).filter(Analysis.id == case.primary_analysis_id).first()
        if analysis:
            return analysis
    return (
        db.query(Analysis)
        .filter(Analysis.case_id == case.id)
        .order_by(Analysis.created_at.desc())
        .first()
    )


def _serialize_case(db: Session, case: Case, include_analysis: bool = True) -> dict:
    data = {
        "id": str(case.id),
        "case_number": case.case_number,
        "title": case.title,
        "description": case.description,
        "status": case.status,
        "priority": case.priority,
        "owner_name": case.owner_name,
        "wallet_address": case.wallet_address,
        "chain": case.chain,
        "timeframe": case.timeframe,
        "primary_analysis_id": str(case.primary_analysis_id) if case.primary_analysis_id else None,
        "created_at": format_utc_iso(case.created_at),
        "updated_at": format_utc_iso(case.updated_at),
        "created_at_utc": format_utc_display(case.created_at),
        "updated_at_utc": format_utc_display(case.updated_at),
    }
    if include_analysis:
        analysis = _case_analysis(db, case)
        data["analysis"] = _analysis_summary(analysis) if analysis else None
    return data


@router.post("/cases")
async def create_case(request: CaseCreateRequest, db: Session = Depends(get_db)):
    """
    Create a case from a wallet analysis.

    Snapshots the wallet address, chain, VASP attribution and risk data
    from the analysis record, stores the owner name and the timeframe the
    analyst was viewing, and links the analysis to the case (both
    Analysis.case_id and Case.primary_analysis_id) so the transaction
    graph can be reopened from the case list.
    """
    try:
        try:
            analysis_uuid = uuid.UUID(request.analysis_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid analysis ID format")

        analysis = db.query(Analysis).filter(Analysis.id == analysis_uuid).first()
        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")

        # One case per analysis: if the analysis is already linked, return
        # the existing case so the client can surface it instead of
        # silently creating a duplicate.
        if analysis.case_id:
            existing = db.query(Case).filter(Case.id == analysis.case_id).first()
            if existing:
                return {
                    "already_exists": True,
                    "case": _serialize_case(db, existing),
                }

        owner_name = request.owner_name.strip()
        if not owner_name:
            raise HTTPException(status_code=422, detail="Owner name is required")

        if request.timeframe and request.timeframe not in VALID_TIMEFRAMES:
            raise HTTPException(status_code=422, detail=f"Invalid timeframe. Must be one of: {', '.join(sorted(VALID_TIMEFRAMES))}")

        wallet = analysis.wallet_address
        short_wallet = f"{wallet[:8]}...{wallet[-6:]}" if len(wallet) > 18 else wallet

        case = Case(
            id=uuid.uuid4(),
            case_number=_next_case_number(db),
            title=f"{owner_name} — {short_wallet}",
            description=(
                f"Investigation of wallet {wallet} on {analysis.chain}."
                + (f" Attributed to {analysis.vasp_name}." if analysis.vasp_name else "")
                + (f" Risk score {analysis.risk_score} ({analysis.risk_level})." if analysis.risk_score is not None else "")
            ),
            status="open",
            priority=_risk_to_priority(analysis.risk_level),
            created_by=_get_default_user_id(db),
            owner_name=owner_name,
            wallet_address=wallet,
            chain=analysis.chain,
            timeframe=request.timeframe,
            primary_analysis_id=analysis.id,
        )
        db.add(case)
        # Flush before assigning the foreign key on `analysis.case_id` so the
        # INSERT runs in the same transaction as the UPDATE — otherwise
        # SQLAlchemy can emit the UPDATE first and the analyses→cases FK
        # check fails with "Key ... is not present in table 'cases'".
        db.flush()
        analysis.case_id = case.id
        db.commit()

        logger.info(f"Case {case.case_number} created from analysis {analysis.id} for wallet {wallet}")
        return {"already_exists": False, "case": _serialize_case(db, case)}

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating case: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to create case: {str(e)}")


@router.get("/cases")
async def list_cases(
    search: Optional[str] = None,
    status: Optional[str] = None,
    no_owner: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    """
    List cases, newest first.

    Optional server-side filters:
    - search: matches case number, wallet address, owner name or title
    - status: open, investigation or closed
    - no_owner: when true, only return cases with no owner name set
      (used by the Cases page's "Draft" filter to find empty records
      that need an analyst to claim them).
    """
    try:
        query = db.query(Case).order_by(Case.created_at.desc())

        if status:
            if status not in CASE_STATUSES:
                raise HTTPException(status_code=422, detail=f"Invalid status. Must be one of: {', '.join(sorted(CASE_STATUSES))}")
            query = query.filter(Case.status == status)

        if no_owner:
            # Empty string treated as missing too — the UI never sends those,
            # but defensive against legacy rows or accidental inserts.
            query = query.filter((Case.owner_name.is_(None)) | (Case.owner_name == ""))

        if search:
            needle = f"%{search.lower()}%"
            # VASP name lives on the linked Analysis, so we LEFT OUTER JOIN to
            # widen the search to "Search cases, wallets, VASPs, owners..."
            # without forcing every case to have an analysis.
            query = query.outerjoin(Analysis, Analysis.id == Case.primary_analysis_id)
            query = query.filter(
                (func.lower(Case.case_number).like(needle))
                | (func.lower(Case.wallet_address).like(needle))
                | (func.lower(Case.owner_name).like(needle))
                | (func.lower(Case.title).like(needle))
                | (func.lower(Analysis.vasp_name).like(needle))
            )

        cases = query.all()
        return {
            "cases": [_serialize_case(db, case) for case in cases],
            "count": len(cases),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing cases: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list cases: {str(e)}")


@router.get("/cases/{case_id}")
async def get_case(case_id: str, db: Session = Depends(get_db)):
    """Retrieve a single case with its analysis snapshot."""
    try:
        try:
            case_uuid = uuid.UUID(case_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid case ID format")

        case = db.query(Case).filter(Case.id == case_uuid).first()
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")

        return _serialize_case(db, case)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving case {case_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to retrieve case: {str(e)}")


@router.patch("/cases/{case_id}")
async def update_case_status(case_id: str, request: CaseStatusUpdateRequest, db: Session = Depends(get_db)):
    """Update a case status (open, investigation or closed)."""
    try:
        try:
            case_uuid = uuid.UUID(case_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid case ID format")

        if request.status not in CASE_STATUSES:
            raise HTTPException(status_code=422, detail=f"Invalid status. Must be one of: {', '.join(sorted(CASE_STATUSES))}")

        case = db.query(Case).filter(Case.id == case_uuid).first()
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")

        case.status = request.status
        case.updated_at = utc_now()
        db.commit()

        return _serialize_case(db, case)

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating case {case_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to update case: {str(e)}")


@router.delete("/cases/{case_id}")
async def delete_case(case_id: str, db: Session = Depends(get_db)):
    """
    Delete a case.

    Linked analyses are kept (they are independent trace results) but
    unlinked first — Analysis.case_id is nullable, so the rows simply
    lose their case association instead of blocking the delete.
    """
    try:
        try:
            case_uuid = uuid.UUID(case_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid case ID format")

        case = db.query(Case).filter(Case.id == case_uuid).first()
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")

        case_number = case.case_number
        db.query(Analysis).filter(Analysis.case_id == case.id).update({"case_id": None})
        db.delete(case)
        db.commit()

        logger.info(f"Case {case_number} deleted")
        return {"deleted": True, "id": case_id, "case_number": case_number}

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting case {case_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to delete case: {str(e)}")


@router.get("/cases/{case_id}/download")
async def download_case(case_id: str, db: Session = Depends(get_db)):
    """
    Return the full case record (including the linked analysis snapshot)
    as a downloadable JSON file. Used by the Cases page's download action
    so analysts can export the saved investigation without re-running it.
    """
    try:
        try:
            case_uuid = uuid.UUID(case_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid case ID format")

        case = db.query(Case).filter(Case.id == case_uuid).first()
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")

        now_utc = utc_now()
        payload = {
            "exported_at": format_utc_iso(now_utc),
            "exported_at_utc": format_utc_display(now_utc),
            "schema_version": 1,
            "case": _serialize_case(db, case),
        }

        body = json.dumps(payload, indent=2, default=str)
        # case_number is filesystem-safe ("2026-CR-0007") and makes the
        # downloaded file easy to recognise in the user's downloads folder.
        filename = f"case-{case.case_number}.json"
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error downloading case {case_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to download case: {str(e)}")
