"""Bounded hop-2 exposure scanner for risk intelligence.

Kept strictly separate from ``TransactionTracer`` (which stops early at the
nearest VASP hop so attribution stays fast and precise). This module expands
only the top-N outgoing counterparties of the analyzed wallet by value,
respects provider rate limits, caches each counterparty's outgoing targets in
Redis, and detects hop-2 mixer (e.g. Tornado Cash) and sanctioned exposure.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy.orm import Session

from src.blockchain import BlockchainFactory
from src.blockchain.base import Transaction
from src.blockchain.cache import BlockchainCache
from src.models import SanctionedAddress, VASPCluster
from src.risk.eth_intelligence import NULL_BURN_ADDRESSES, lookup_mixer
from src.utils.config import settings
from src.utils.logger import logger

_SKIP_ADDRESSES: Set[str] = set(NULL_BURN_ADDRESSES) | {"", "unknown", "contract_creation"}


def select_top_outgoing_counterparties(
    wallet_address: str,
    transactions: Sequence[Transaction],
    top_n: int = 25,
    exclude_addresses: Optional[Iterable[str]] = None,
) -> List[Tuple[str, float]]:
    """Aggregate outgoing transfer value per recipient and return top-N addresses."""
    self_key = (wallet_address or "").strip().lower()
    excluded = {a.strip().lower() for a in (exclude_addresses or []) if a} | _SKIP_ADDRESSES
    if self_key:
        excluded.add(self_key)

    totals: Dict[str, float] = {}
    for tx in transactions or []:
        frm = (tx.from_address or "").strip().lower()
        to = (tx.to_address or "").strip().lower()
        if frm != self_key or not to or to in excluded:
            continue
        # Prioritize native ETH/normal/internal value so raw ERC-20 token units
        # do not distort ranking.
        tx_type = (getattr(tx, "tx_type", "normal") or "normal").lower()
        asset = (tx.asset or "ETH").upper()
        if tx_type == "erc20" and asset != "ETH":
            continue
        val = float(tx.value or 0.0)
        if val <= 0:
            continue
        totals[to] = totals.get(to, 0.0) + val

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    return ranked[: max(0, int(top_n))]


class Hop2ExposureScanner:
    """Bounded, rate-limited, Redis-cached hop-2 mixer & sanctions scanner."""

    CACHE_PREFIX = "risk_hop2_cp_v1"

    def __init__(
        self,
        db: Session,
        api: Optional[Any] = None,
        cache: Optional[BlockchainCache] = None,
        top_n: Optional[int] = None,
        tx_limit: Optional[int] = None,
        cache_ttl: Optional[int] = None,
        min_delay_seconds: Optional[float] = None,
    ):
        self.db = db
        self.api = api
        self.top_n = settings.RISK_HOP2_TOP_N if top_n is None else int(top_n)
        self.tx_limit = settings.RISK_HOP2_TX_LIMIT if tx_limit is None else int(tx_limit)
        self.cache_ttl = settings.RISK_HOP2_CACHE_TTL if cache_ttl is None else int(cache_ttl)
        self.min_delay_seconds = (
            settings.RISK_HOP2_MIN_DELAY_SECONDS
            if min_delay_seconds is None
            else float(min_delay_seconds)
        )
        if cache is not None:
            self.cache = cache
        else:
            try:
                self.cache = BlockchainCache()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Hop-2 scanner Redis cache unavailable: {exc}")
                self.cache = None

    def _load_verified_vasps(self, chain: str) -> Set[str]:
        try:
            rows = (
                self.db.query(VASPCluster.address)
                .filter(VASPCluster.chain == chain, VASPCluster.verified.is_(True))
                .all()
            )
            return {r[0].lower() for r in rows if r and r[0]}
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug(f"Could not load verified VASPs for hop-2 skip list: {exc}")
            return set()

    def _load_sanctions_map(self, chain: str) -> Dict[str, Dict[str, str]]:
        try:
            rows = (
                self.db.query(SanctionedAddress)
                .filter(SanctionedAddress.chain == chain)
                .all()
            )
            return {
                r.address.lower(): {
                    "entity_name": r.entity_name or r.sanction_type,
                    "sanction_type": r.sanction_type or "sanctioned",
                }
                for r in rows
                if r and r.address
            }
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug(f"Could not load sanctions map for hop-2 scan: {exc}")
            return {}

    def _cache_get(self, chain: str, address: str) -> Optional[Dict[str, Any]]:
        if self.cache is None:
            return None
        try:
            return self.cache.get(self.CACHE_PREFIX, chain, address, self.tx_limit)
        except Exception:
            return None

    def _cache_set(self, chain: str, address: str, payload: Dict[str, Any]) -> None:
        if self.cache is None:
            return
        try:
            self.cache.set(
                self.CACHE_PREFIX,
                payload,
                self.cache_ttl,
                chain,
                address,
                self.tx_limit,
            )
        except Exception:
            pass

    async def scan_wallet_hop2_exposure(
        self,
        wallet_address: str,
        chain: str,
        transactions: Sequence[Transaction],
        hop1_exclude: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        """Expand top-N outgoing counterparties to check hop-2 mixer & sanction exposure."""
        chain_l = (chain or "ethereum").strip().lower()
        self_key = (wallet_address or "").strip().lower()

        verified_vasps = self._load_verified_vasps(chain_l)
        sanctions_map = self._load_sanctions_map(chain_l)
        direct_hop1_exclude = {a.lower() for a in (hop1_exclude or []) if a}

        # Skip expanding verified exchange wallets (huge fan-out, not mule wallets)
        top_cps = select_top_outgoing_counterparties(
            wallet_address=self_key,
            transactions=transactions,
            top_n=self.top_n,
            exclude_addresses=verified_vasps,
        )

        if not top_cps:
            return {
                "scanned": True,
                "top_n": self.top_n,
                "counterparties_considered": 0,
                "counterparties_scanned": 0,
                "api_calls": 0,
                "cache_hits": 0,
                "hop2_mixers": [],
                "hop2_sanctioned": [],
            }

        api = self.api or BlockchainFactory.create(chain_l)
        api_calls = 0
        cache_hits = 0
        scanned = 0
        last_api_ts = 0.0

        hop2_mixers: List[Dict[str, Any]] = []
        hop2_sanctioned: List[Dict[str, Any]] = []
        seen_mixer_pairs: Set[Tuple[str, str]] = set()
        seen_sanction_pairs: Set[Tuple[str, str]] = set()

        for cp, value_sent in top_cps:
            cached = self._cache_get(chain_l, cp)
            if isinstance(cached, dict) and isinstance(cached.get("outgoing_targets"), list):
                outgoing_targets: List[str] = [str(a).lower() for a in cached["outgoing_targets"]]
                cache_hits += 1
            else:
                if last_api_ts > 0 and self.min_delay_seconds > 0:
                    elapsed = time.monotonic() - last_api_ts
                    if elapsed < self.min_delay_seconds:
                        await asyncio.sleep(self.min_delay_seconds - elapsed)
                try:
                    last_api_ts = time.monotonic()
                    cp_txs = await api.get_transactions(cp, limit=self.tx_limit)
                    api_calls += 1
                except Exception as exc:
                    logger.warning(f"Hop-2 scan failed fetching txs for {cp}: {exc}")
                    continue

                targets_set: Set[str] = set()
                for tx in cp_txs or []:
                    frm = (tx.from_address or "").strip().lower()
                    to = (tx.to_address or "").strip().lower()
                    if frm == cp and to and to not in _SKIP_ADDRESSES:
                        targets_set.add(to)
                outgoing_targets = sorted(targets_set)
                self._cache_set(chain_l, cp, {"outgoing_targets": outgoing_targets})

            scanned += 1

            for dst in outgoing_targets:
                if dst == self_key or dst == cp:
                    continue

                mixer_label = lookup_mixer(dst) if chain_l == "ethereum" else None
                if mixer_label:
                    pair = (cp, dst)
                    if pair not in seen_mixer_pairs:
                        seen_mixer_pairs.add(pair)
                        hop2_mixers.append({
                            "intermediate_address": cp,
                            "value_sent_to_intermediate": round(value_sent, 6),
                            "mixer_address": dst,
                            "mixer_label": mixer_label,
                        })
                    continue

                # Avoid double-counting addresses already directly connected at hop 1
                if dst in direct_hop1_exclude:
                    continue

                sanc = sanctions_map.get(dst)
                if sanc:
                    pair = (cp, dst)
                    if pair not in seen_sanction_pairs:
                        seen_sanction_pairs.add(pair)
                        hop2_sanctioned.append({
                            "intermediate_address": cp,
                            "value_sent_to_intermediate": round(value_sent, 6),
                            "sanctioned_address": dst,
                            "entity_name": sanc["entity_name"],
                            "sanction_type": sanc["sanction_type"],
                        })

        logger.info(
            f"Hop-2 exposure scan for {wallet_address}: scanned={scanned}/{len(top_cps)} "
            f"(api_calls={api_calls}, cache_hits={cache_hits}, "
            f"hop2_mixers={len(hop2_mixers)}, hop2_sanctioned={len(hop2_sanctioned)})"
        )

        return {
            "scanned": True,
            "top_n": self.top_n,
            "counterparties_considered": len(top_cps),
            "counterparties_scanned": scanned,
            "api_calls": api_calls,
            "cache_hits": cache_hits,
            "hop2_mixers": hop2_mixers,
            "hop2_sanctioned": hop2_sanctioned,
        }
