"""Search stored investigations, wallets, and provider attributions."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from src.database.session import get_db
from src.models import Analysis, Case, VASPCluster, WatchlistWallet
from src.utils.provider_names import PROVIDER_ALIASES, canonical_provider_name

router = APIRouter()
RESULT_LIMIT = 6


@router.get("/search")
def search_workspace(q: str = Query(min_length=2, max_length=128), db: Session = Depends(get_db)):
    needle = q.strip().lower()
    if len(needle) < 2:
        return {"cases": [], "wallets": [], "providers": []}

    def matches(column):
        return func.lower(column).contains(needle, autoescape=True)

    cases = (
        db.query(Case.id, Case.case_number, Case.title)
        .filter(or_(matches(Case.case_number), matches(Case.title), matches(Case.owner_name), matches(Case.wallet_address)))
        .order_by(Case.created_at.desc(), Case.id)
        .limit(RESULT_LIMIT)
        .all()
    )
    ranked_wallets = (
        db.query(
            Analysis.id, Analysis.wallet_address.label("address"), Analysis.chain,
            Analysis.created_at,
            func.row_number().over(
                partition_by=(Analysis.chain, func.lower(Analysis.wallet_address)),
                order_by=(Analysis.created_at.desc(), Analysis.id),
            ).label("rank"),
        )
        .filter(Analysis.status == "completed", matches(Analysis.wallet_address))
        .subquery()
    )
    analyses = (
        db.query(ranked_wallets.c.id, ranked_wallets.c.address, ranked_wallets.c.chain)
        .filter(ranked_wallets.c.rank == 1)
        .order_by(ranked_wallets.c.created_at.desc(), ranked_wallets.c.id)
        .limit(RESULT_LIMIT)
        .all()
    )
    wallet_results = [
        {"analysis_id": str(row.id), "address": row.address, "chain": row.chain, "label": None}
        for row in analyses
    ]
    if len(wallet_results) < RESULT_LIMIT:
        analyzed_addresses = {row.address.lower() for row in analyses}
        saved_wallets = (
            db.query(WatchlistWallet.analysis_id, WatchlistWallet.address, WatchlistWallet.chain, WatchlistWallet.label)
            .filter(or_(matches(WatchlistWallet.address), matches(WatchlistWallet.label)))
            .filter(func.lower(WatchlistWallet.address).notin_(analyzed_addresses))
            .order_by(WatchlistWallet.updated_at.desc(), WatchlistWallet.id)
            .limit(RESULT_LIMIT - len(wallet_results))
            .all()
        )
        wallet_results.extend(
            {
                "analysis_id": str(row.analysis_id) if row.analysis_id else None,
                "address": row.address, "chain": row.chain, "label": row.label,
            }
            for row in saved_wallets
        )

    verified_address = func.min(VASPCluster.address).filter(VASPCluster.verified.is_(True))
    provider_name = func.lower(VASPCluster.vasp_name)
    provider_group = case({
        alias.lower(): canonical.lower()
        for canonical, aliases in PROVIDER_ALIASES.items()
        for alias in aliases
    }, value=provider_name, else_=provider_name)
    matching_aliases = {
        canonical.lower() for canonical, aliases in PROVIDER_ALIASES.items()
        if any(needle in name.lower() for name in (canonical, *aliases))
    }
    providers = (
        db.query(
            func.min(VASPCluster.vasp_name).label("name"),
            func.coalesce(verified_address, func.min(VASPCluster.address)).label("address"),
        )
        .filter(VASPCluster.chain == "ethereum", or_(matches(VASPCluster.vasp_name), provider_group.in_(matching_aliases)))
        .group_by(provider_group)
        .order_by(provider_group)
        .limit(RESULT_LIMIT)
        .all()
    )
    return {
        "cases": [{"id": str(row.id), "number": row.case_number, "title": row.title} for row in cases],
        "wallets": wallet_results,
        "providers": [{"name": canonical_provider_name(row.name), "address": row.address} for row in providers],
    }
