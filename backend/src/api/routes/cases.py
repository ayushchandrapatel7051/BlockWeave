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
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.session import get_db
from src.models import Analysis, Case, CaseActivity, User
from src.utils.logger import logger
from src.utils.time_utils import format_utc_display, format_utc_iso, utc_now

router = APIRouter()

CASE_STATUSES = {"open", "investigation", "closed"}
STATUS_LABELS = {"open": "Active", "investigation": "In progress", "closed": "Closed"}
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


class CaseNoteRequest(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    request_id: uuid.UUID


class CaseEvidenceRequest(BaseModel):
    tx_hash: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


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


def _find_case(db: Session, case_id: str, *, for_update: bool = False) -> Case:
    try:
        case_uuid = uuid.UUID(case_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid case ID format")
    query = db.query(Case).filter(Case.id == case_uuid)
    case = (query.with_for_update() if for_update else query).first()
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def _serialize_activity(event: CaseActivity) -> dict:
    return {
        "id": str(event.id),
        "kind": event.kind,
        "detail": event.detail,
        "created_at": format_utc_iso(event.created_at),
    }


def _add_activity(db: Session, case: Case, kind: str, detail: dict, event_key: Optional[str] = None) -> dict:
    """Add an event to a locked case and commit it together with the case update."""
    event = CaseActivity(case_id=case.id, kind=kind, detail=detail, event_key=event_key)
    case.updated_at = utc_now()
    db.add(event)
    db.commit()
    return _serialize_activity(event)


def _find_activity(db: Session, case: Case, key: str) -> Optional[CaseActivity]:
    return db.query(CaseActivity).filter_by(case_id=case.id, event_key=key).first()


def _report_draft(case: dict, events: list[dict]) -> str:
    analysis = case.get("analysis") or {}
    lines = [
        f"Investigation report draft | {case['case_number']}",
        case["title"],
        "",
        "CASE SUMMARY",
        f"Status: {STATUS_LABELS.get(case['status'], 'Unknown')}",
        f"Owner: {case['owner_name'] or 'Unassigned'}",
        f"Wallet: {case['wallet_address'] or 'Unavailable'}",
        f"Network: {case['chain'] or 'Unavailable'}",
        f"Review window: {case['timeframe'] or 'Default analysis window'}",
    ]
    if analysis.get("analysis_id"):
        lines.append(f"Analysis record: {analysis['analysis_id']}")
    if analysis.get("completed_at"):
        lines.append(f"Analysis completed (UTC): {analysis['completed_at']}")
    if analysis.get("risk_score") is not None:
        lines.append(f"Analysis risk score: {analysis['risk_score']}/100")
    if analysis.get("vasp_name"):
        lines.append(f"Attributed service provider: {analysis['vasp_name']}")

    evidence = [event for event in events if event["kind"] == "evidence"]
    lines.extend(["", f"PINNED TRANSACTIONS ({len(evidence)})"])
    if not evidence:
        lines.append("No transaction evidence pinned.")
    for index, event in enumerate(evidence, start=1):
        detail = event["detail"]
        lines.append(f"{index}. {detail['tx_hash']} ({detail['chain']})")
        for transfer in detail["transfers"]:
            value = transfer["value"] if transfer["value"] is not None else "Unknown amount"
            asset = f" {transfer['asset']}" if transfer["asset"] else ""
            lines.append(f"   {transfer['source']} → {transfer['target']} | {value}{asset} | {transfer['timestamp'] or 'Time unavailable'}")
        source = "Graph index for legacy analysis" if detail.get("source") == "graph_index" else "Saved analysis"
        lines.append(f"   Source: {source} {detail['analysis_id']} | Pinned (UTC): {event['created_at']}")

    notes = [event for event in events if event["kind"] == "note"]
    lines.extend(["", f"ANALYST NOTES ({len(notes)})"])
    if not notes:
        lines.append("No analyst notes recorded.")
    for event in notes:
        lines.extend([event["created_at"], event["detail"]["body"], ""])
    return "\n".join(lines).rstrip() + "\n"


def _serialize_workspace(db: Session, case: Case) -> dict:
    record = _serialize_case(db, case)
    events = [
        _serialize_activity(event)
        for event in db.query(CaseActivity).filter_by(case_id=case.id)
        .order_by(CaseActivity.created_at.desc(), CaseActivity.id.desc()).all()
    ]
    activity = [*events, {
        "id": f"{case.id}-created",
        "kind": "created",
        "detail": {},
        "created_at": record["created_at"],
    }]
    return {"case": record, "activity": activity, "report_draft": _report_draft(record, events)}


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
        case = _find_case(db, case_id, for_update=True)
        if request.status not in CASE_STATUSES:
            raise HTTPException(status_code=422, detail=f"Invalid status. Must be one of: {', '.join(sorted(CASE_STATUSES))}")

        if case.status != request.status:
            previous = case.status
            case.status = request.status
            _add_activity(db, case, "status", {"from": previous, "to": request.status})

        return _serialize_case(db, case)

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating case {case_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to update case: {str(e)}")


@router.get("/cases/{case_id}/workspace")
def get_case_workspace(case_id: str, db: Session = Depends(get_db)):
    return _serialize_workspace(db, _find_case(db, case_id))


@router.post("/cases/{case_id}/notes")
def add_case_note(case_id: str, request: CaseNoteRequest, db: Session = Depends(get_db)):
    case = _find_case(db, case_id, for_update=True)
    key = f"note:{request.request_id}"
    existing = _find_activity(db, case, key)
    if existing:
        if existing.detail["body"] != request.body:
            raise HTTPException(status_code=409, detail="This note request was already used with different text.")
        return _serialize_activity(existing)
    return _add_activity(db, case, "note", {"body": request.body}, event_key=key)


@router.post("/cases/{case_id}/evidence")
def pin_case_evidence(case_id: str, request: CaseEvidenceRequest, db: Session = Depends(get_db)):
    case = _find_case(db, case_id, for_update=True)
    requested_hash = request.tx_hash.lower()
    key = f"evidence:{requested_hash}"
    existing = _find_activity(db, case, key)
    if existing:
        return _serialize_activity(existing)

    analysis = _case_analysis(db, case)
    graph = (analysis.graph_data or {}) if analysis else {}
    source = "saved_analysis"
    if analysis and not graph:
        # For legacy analyses, the graph viewer reads the same wallet and chain from the index.
        try:
            from src.graph.store import get_graph_store

            graph = get_graph_store().get_graph(analysis.wallet_address, analysis.chain) or {}
            source = "graph_index"
        except Exception as error:
            logger.warning(f"Could not load legacy graph for case {case_id}: {error}")
    matches = [
        edge for edge in (graph.get("edges") or [])
        if edge.get("tx_hash") and edge["tx_hash"].lower() == requested_hash
    ]
    if not matches:
        raise HTTPException(status_code=404, detail="Transaction was not found in this case's analysis graph.")
    fields = ("source", "target", "value", "asset", "timestamp", "block_number", "status")
    detail = {
        "tx_hash": matches[0]["tx_hash"],
        "chain": analysis.chain,
        "analysis_id": str(analysis.id),
        "source": source,
        "transfers": [{field: edge.get(field) for field in fields} for edge in matches],
    }
    return _add_activity(db, case, "evidence", detail, event_key=key)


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
        workspace = _serialize_workspace(db, case)
        payload = {
            "exported_at": format_utc_iso(now_utc),
            "exported_at_utc": format_utc_display(now_utc),
            "schema_version": 2,
            **workspace,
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
