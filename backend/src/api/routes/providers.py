"""Exchange registry coverage, wallet evidence, and related investigations."""
from collections import defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from src.utils.provider_names import canonical_provider_name, provider_names
from src.database.session import get_db
from src.models import Analysis, Case, SanctionedAddress, VASPCluster
from src.utils.time_utils import format_utc_iso, utc_now

router = APIRouter()


@router.get("/providers")
def list_providers(db: Session = Depends(get_db)):
    coverage = (
        db.query(
            VASPCluster.vasp_name, VASPCluster.chain, VASPCluster.vasp_type,
            func.count(VASPCluster.id).label("wallets"),
            func.count(VASPCluster.id).filter(VASPCluster.verified.is_(True)).label("verified"),
        )
        .group_by(VASPCluster.vasp_name, VASPCluster.chain, VASPCluster.vasp_type)
        .order_by(VASPCluster.vasp_name)
    )
    providers = {}
    for row in coverage:
        name = canonical_provider_name(row.vasp_name)
        entry = providers.setdefault(name.casefold(), {
            "name": name, "aliases": provider_names(name)[1:], "types": set(), "chains": {},
        })
        if row.vasp_type:
            entry["types"].add(row.vasp_type)
        chain = entry["chains"].setdefault(row.chain, {"wallet_count": 0, "verified_count": 0})
        chain["wallet_count"] += row.wallets
        chain["verified_count"] += row.verified
    return {
        "checked_at": format_utc_iso(utc_now()),
        "providers": [
            {**entry, "types": sorted(entry["types"])}
            for _, entry in sorted(providers.items())
        ],
    }


@router.get("/providers/details")
def provider_details(
    name: str = Query(min_length=1, max_length=255),
    chain: str | None = Query(default=None, min_length=1, max_length=32),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    names = tuple(alias.lower() for alias in provider_names(name))
    registry = db.query(VASPCluster).filter(func.lower(VASPCluster.vasp_name).in_(names))
    if chain:
        registry = registry.filter(VASPCluster.chain == chain)
    wallet_count, last_verified = registry.with_entities(
        func.count(VASPCluster.id),
        func.max(case((VASPCluster.verified.is_(True), VASPCluster.last_verified))),
    ).one()
    wallets = registry.order_by(
        (VASPCluster.verified.is_(True)).desc(),
        (VASPCluster.chain == "ethereum").desc(),
        VASPCluster.last_verified.desc().nulls_last(),
        VASPCluster.id,
    ).offset(offset).limit(limit).all()
    address_flags = defaultdict(list)
    if wallets:
        addresses = {(wallet.chain, wallet.address.lower()) for wallet in wallets}
        matches = (
            db.query(SanctionedAddress)
            .filter(tuple_(SanctionedAddress.chain, SanctionedAddress.address).in_(addresses))
            .order_by(SanctionedAddress.listed_date.desc().nulls_last(), SanctionedAddress.id)
        )
        for match in matches:
            address_flags[(match.chain, match.address)].append({
                "id": match.id, "label": match.entity_name, "kind": match.sanction_type,
                "source": match.source, "listed_at": format_utc_iso(match.listed_date),
            })

    linked = aliased(Analysis)
    latest_analysis = (
        select(linked.id).where(linked.case_id == Case.id)
        .order_by(linked.created_at.desc(), linked.id).limit(1).correlate(Case).scalar_subquery()
    )
    cases = (
        db.query(Case.id, Case.case_number, Case.title, Case.status)
        .join(Analysis, or_(
            Analysis.id == Case.primary_analysis_id,
            (Case.primary_analysis_id.is_(None)) & (Analysis.id == latest_analysis),
        ))
        .filter(Analysis.status == "completed", func.lower(Analysis.vasp_name).in_(names))
        .order_by(Case.updated_at.desc().nulls_last(), Case.id).limit(10).all()
    )
    return {
        "checked_at": format_utc_iso(utc_now()),
        "last_verified": format_utc_iso(last_verified),
        "wallet_count": wallet_count,
        "wallets": [
            {
                "id": wallet.id, "address": wallet.address, "chain": wallet.chain,
                "address_type": wallet.address_type, "source": wallet.source, "verified": bool(wallet.verified),
                "last_verified": format_utc_iso(wallet.last_verified),
                "flags": address_flags.get((wallet.chain, wallet.address.lower()), []),
            }
            for wallet in wallets
        ],
        "cases": [{"id": str(row.id), "number": row.case_number, "title": row.title, "status": row.status} for row in cases],
    }
