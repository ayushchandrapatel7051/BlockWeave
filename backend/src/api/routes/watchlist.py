"""Saved wallets for the shared investigation workspace."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, load_only

from src.blockchain import BlockchainFactory
from src.database.session import get_db
from src.models import Analysis, WatchlistWallet

router = APIRouter()


class WatchWalletRequest(BaseModel):
    address: str = Field(min_length=1, max_length=255)
    chain: str = Field(min_length=1, max_length=50)
    label: str | None = Field(default=None, max_length=160)
    analysis_id: UUID | None = None


class WatchWalletRecord(BaseModel):
    id: UUID
    address: str
    chain: str
    label: str | None
    analysis_id: UUID | None
    risk_score: int | None
    analyzed_at: datetime | None
    last_activity: datetime | None
    created_at: datetime
    updated_at: datetime


def _canonical_wallet(address: str, chain: str) -> tuple[str, str]:
    address = address.strip()
    chain = chain.strip().lower()
    aliases = {"eth": "ethereum", "btc": "bitcoin", "trx": "tron"}
    chain = aliases.get(chain, chain)
    if chain not in BlockchainFactory.supported_chains():
        raise HTTPException(status_code=422, detail="Choose a supported blockchain.")
    api = BlockchainFactory.create(chain)
    if not api.validate_address(address):
        raise HTTPException(status_code=422, detail=f"Enter a valid {chain.title()} wallet address.")
    if chain == "ethereum" or (chain == "bitcoin" and address.lower().startswith("bc1")):
        address = address.lower()
    return address, chain


def _wallet_query(db: Session):
    return db.query(WatchlistWallet).options(joinedload(WatchlistWallet.analysis).load_only(
        Analysis.risk_score, Analysis.last_active, Analysis.completed_at,
    ))


def _serialize(wallet: WatchlistWallet) -> WatchWalletRecord:
    analysis = wallet.analysis
    return WatchWalletRecord(
        id=wallet.id,
        address=wallet.address,
        chain=wallet.chain,
        label=wallet.label,
        analysis_id=wallet.analysis_id,
        risk_score=analysis.risk_score if analysis else None,
        analyzed_at=analysis.completed_at if analysis else None,
        last_activity=analysis.last_active if analysis else None,
        created_at=wallet.created_at,
        updated_at=wallet.updated_at,
    )


@router.get("/watchlist", response_model=list[WatchWalletRecord])
def list_watchlist(
    search: str | None = Query(default=None, max_length=255),
    address: str | None = Query(default=None, max_length=255),
    chain: str | None = Query(default=None, max_length=50),
    db: Session = Depends(get_db),
) -> list[WatchWalletRecord]:
    query = _wallet_query(db)
    if address is not None and chain is not None:
        address, chain = _canonical_wallet(address, chain)
        query = query.filter_by(address=address, chain=chain)
    if search and search.strip():
        term = search.strip()
        query = query.filter(or_(
            WatchlistWallet.address.icontains(term, autoescape=True),
            WatchlistWallet.label.icontains(term, autoescape=True),
        ))
    return [_serialize(wallet) for wallet in query.order_by(WatchlistWallet.created_at.desc()).all()]


@router.post("/watchlist", response_model=WatchWalletRecord)
def save_wallet(request: WatchWalletRequest, db: Session = Depends(get_db)) -> WatchWalletRecord:
    address, chain = _canonical_wallet(request.address, request.chain)
    label = (request.label.strip() or None) if request.label is not None else None
    analysis = None
    if request.analysis_id is not None:
        analysis = db.query(Analysis).options(load_only(
            Analysis.wallet_address, Analysis.chain, Analysis.status, Analysis.completed_at,
        )).filter_by(id=request.analysis_id).first()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Wallet analysis could not be found.")
        if _canonical_wallet(analysis.wallet_address, analysis.chain) != (address, chain):
            raise HTTPException(status_code=422, detail="That analysis belongs to a different wallet.")
        if analysis.status != "completed":
            raise HTTPException(status_code=409, detail="Wait for the wallet analysis to finish.")

    # Retry against the existing row if another request inserts this wallet first.
    existing_query = db.query(WatchlistWallet).filter_by(address=address, chain=chain).with_for_update()
    wallet = existing_query.first()
    if wallet is None:
        wallet = WatchlistWallet(address=address, chain=chain, label=label, analysis_id=request.analysis_id)
        try:
            with db.begin_nested():
                db.add(wallet)
                db.flush()
        except IntegrityError:
            wallet = existing_query.one_or_none()
            if wallet is None:
                raise

    if request.label is not None:
        wallet.label = label
    if analysis is not None and wallet.analysis_id != analysis.id:
        current = wallet.analysis
        if current is None or current.completed_at is None or (
            analysis.completed_at is not None and analysis.completed_at >= current.completed_at
        ):
            wallet.analysis_id = analysis.id
    wallet_id = wallet.id
    db.commit()
    saved_wallet = _wallet_query(db).filter_by(id=wallet_id).one_or_none()
    if saved_wallet is None:
        raise HTTPException(status_code=404, detail="Wallet was removed from the watchlist.")
    return _serialize(saved_wallet)


@router.delete("/watchlist/{wallet_id}", status_code=204)
def remove_wallet(wallet_id: UUID, db: Session = Depends(get_db)) -> Response:
    db.query(WatchlistWallet).filter_by(id=wallet_id).delete()
    db.commit()
    return Response(status_code=204)
