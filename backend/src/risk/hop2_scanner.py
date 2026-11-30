"""Bounded hop-2 exposure scanner for risk intelligence.

Kept strictly separate from ``TransactionTracer`` (which stops early at the
nearest VASP hop so attribution stays fast and precise). This module expands
only the top-N outgoing counterparties of the analyzed wallet by native ETH
value, skips verified VASPs, deployed smart contracts (``eth_getCode != '0x'``),
and high-fan-out hubs (``unique_counterparties > RISK_HOP2_MAX_FANOUT``),
parallelizes Etherscan calls across all configured API keys with per-key
``KeyRateLimiter`` throttling, caches both contract checks and counterparty
outgoing targets in Redis, and detects hop-2 exposure to actual mixing
contracts (Router, Proxy, pool instances) and sanctioned entities.
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import aiohttp
from sqlalchemy.orm import Session

from src.bigdata.eth_parallel_collector import (
    AdaptiveThrottleGate,
    KeyRateLimiter,
    load_api_keys_from_env_file,
)
from src.blockchain import BlockchainFactory
from src.blockchain.base import BlockchainAPIError, Transaction
from src.blockchain.cache import BlockchainCache
from src.blockchain.ethereum import EthereumAPI
from src.models import SanctionedAddress, VASPCluster
from src.risk.eth_intelligence import (
    NULL_BURN_ADDRESSES,
    is_non_mixing_protocol_contract,
    lookup_mixing_contract,
)
from src.utils.config import settings
from src.utils.logger import logger

_SKIP_ADDRESSES: Set[str] = set(NULL_BURN_ADDRESSES) | {"", "unknown", "contract_creation"}


def load_configured_etherscan_keys(keys_file: Optional[str] = None) -> List[str]:
    """Load all configured Ethereum Etherscan API keys without logging raw values."""
    keys: List[str] = []
    seen: Set[str] = set()

    configured_file = keys_file or getattr(settings, "ETHERSCAN_KEYS_FILE", "eth.env")
    if configured_file:
        candidates = [
            Path(configured_file),
            Path(__file__).resolve().parents[2] / configured_file,
        ]
        for path in candidates:
            if path.is_file():
                try:
                    loaded = load_api_keys_from_env_file(path)
                    for k in loaded:
                        if k not in seen:
                            seen.add(k)
                            keys.append(k)
                except Exception as exc:
                    logger.debug(f"Could not load Etherscan keys from {path}: {exc}")
                break

    single = (settings.ETHERSCAN_API_KEY or "").strip()
    if single:
        if single in seen:
            # Place the primary key last so idle secondary keys absorb the
            # immediate burst right after attribution_trace finishes.
            keys = [k for k in keys if k != single] + [single]
        else:
            seen.add(single)
            keys.append(single)

    return keys


def select_top_outgoing_counterparties(
    wallet_address: str,
    transactions: Sequence[Transaction],
    top_n: int = 25,
    exclude_addresses: Optional[Iterable[str]] = None,
) -> List[Tuple[str, float]]:
    """Aggregate outgoing native ETH transfer value per recipient and return top-N."""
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


class _KeySlot:
    """One API client paired with its independent per-key rate limiter."""

    def __init__(self, key_id: str, api: Any, limiter: KeyRateLimiter):
        self.key_id = key_id
        self.api = api
        self.limiter = limiter


class Hop2ExposureScanner:
    """Bounded, parallel, rate-limited, Redis-cached hop-2 mixer & sanctions scanner."""

    CACHE_PREFIX = "risk_hop2_cp_v2"
    CONTRACT_CACHE_PREFIX = "risk_hop2_is_contract_v1"

    def __init__(
        self,
        db: Session,
        api: Optional[Any] = None,
        cache: Optional[BlockchainCache] = None,
        top_n: Optional[int] = None,
        tx_limit: Optional[int] = None,
        max_fanout: Optional[int] = None,
        cache_ttl: Optional[int] = None,
        contract_cache_ttl: Optional[int] = None,
        min_delay_seconds: Optional[float] = None,
        key_rps: Optional[float] = None,
        api_keys: Optional[Sequence[str]] = None,
    ):
        self.db = db
        self.api = api
        self.top_n = settings.RISK_HOP2_TOP_N if top_n is None else int(top_n)
        self.tx_limit = settings.RISK_HOP2_TX_LIMIT if tx_limit is None else int(tx_limit)
        self.max_fanout = (
            getattr(settings, "RISK_HOP2_MAX_FANOUT", 500)
            if max_fanout is None
            else int(max_fanout)
        )
        self.cache_ttl = settings.RISK_HOP2_CACHE_TTL if cache_ttl is None else int(cache_ttl)
        self.contract_cache_ttl = (
            getattr(settings, "RISK_HOP2_CONTRACT_CACHE_TTL", 604800)
            if contract_cache_ttl is None
            else int(contract_cache_ttl)
        )
        self.min_delay_seconds = (
            settings.RISK_HOP2_MIN_DELAY_SECONDS
            if min_delay_seconds is None
            else float(min_delay_seconds)
        )
        self.key_rps = (
            getattr(settings, "RISK_HOP2_KEY_RPS", 1.78)
            if key_rps is None
            else float(key_rps)
        )
        self.api_keys: Optional[List[str]] = list(api_keys) if api_keys is not None else None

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

    def _contract_cache_get(self, chain: str, address: str) -> Optional[bool]:
        if self.cache is None:
            return None
        try:
            val = self.cache.get(self.CONTRACT_CACHE_PREFIX, chain, address)
            if isinstance(val, bool):
                return val
            if isinstance(val, dict) and isinstance(val.get("is_contract"), bool):
                return val["is_contract"]
            return None
        except Exception:
            return None

    def _contract_cache_set(self, chain: str, address: str, is_contract: bool) -> None:
        if self.cache is None:
            return
        try:
            self.cache.set(
                self.CONTRACT_CACHE_PREFIX,
                {"is_contract": bool(is_contract)},
                self.contract_cache_ttl,
                chain,
                address,
            )
        except Exception:
            pass

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(
            needle in msg
            for needle in ("rate limit", "max calls per sec", "too many requests", "busy")
        )

    async def _call_with_pool(
        self,
        pool: List[_KeySlot],
        rr_state: Dict[str, int],
        throttle_gate: AdaptiveThrottleGate,
        method_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Issue one pipelined RPC call via round-robin key selection + KeyRateLimiter."""
        attempts = max(3, min(len(pool) + 1, 5))
        last_exc: Optional[Exception] = None
        for attempt in range(attempts):
            idx = rr_state["idx"] % len(pool)
            rr_state["idx"] += 1
            slot = pool[idx]

            await throttle_gate.wait_if_paused()
            await slot.limiter.acquire()

            method = getattr(slot.api, method_name)
            try:
                res = await method(*args, **kwargs)
                slot.limiter.on_success()
                return res
            except Exception as exc:
                last_exc = exc
                if self._is_rate_limit_error(exc):
                    slot.limiter.on_rate_limit()
                    throttle_gate.record_rate_limit(slot.key_id)
                    await asyncio.sleep(0.25 * (attempt + 1))
                    continue
                raise

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Hop-2 RPC call {method_name} failed after retries")

    def _try_cache_hit(self, chain_l: str, cp: str) -> Optional[Dict[str, Any]]:
        """Return resolved counterparty result from Redis cache if present."""
        cached = self._cache_get(chain_l, cp)
        if not isinstance(cached, dict):
            return None
        if cached.get("skipped_contract") is True:
            return {
                "cp": cp,
                "outgoing_targets": [],
                "api_calls": 0,
                "cache_hit": True,
                "skipped_contract": True,
                "skipped_high_fanout": False,
                "scanned": False,
            }
        if cached.get("skipped_high_fanout") is True:
            return {
                "cp": cp,
                "outgoing_targets": [],
                "api_calls": 0,
                "cache_hit": True,
                "skipped_contract": False,
                "skipped_high_fanout": True,
                "scanned": False,
            }
        if isinstance(cached.get("outgoing_targets"), list):
            cached_fanout = cached.get("unique_counterparty_count")
            if (
                self.max_fanout > 0
                and isinstance(cached_fanout, int)
                and cached_fanout > self.max_fanout
            ):
                return {
                    "cp": cp,
                    "outgoing_targets": [],
                    "api_calls": 0,
                    "cache_hit": True,
                    "skipped_contract": False,
                    "skipped_high_fanout": True,
                    "scanned": False,
                }
            return {
                "cp": cp,
                "outgoing_targets": [str(a).lower() for a in cached["outgoing_targets"]],
                "api_calls": 0,
                "cache_hit": True,
                "skipped_contract": False,
                "skipped_high_fanout": False,
                "scanned": True,
            }
        return None

    async def _expand_counterparty_pooled(
        self,
        chain_l: str,
        cp: str,
        pool: List[_KeySlot],
        rr_state: Dict[str, int],
        throttle_gate: AdaptiveThrottleGate,
        sem: asyncio.Semaphore,
    ) -> Dict[str, Any]:
        """Resolve one uncached hop-1 counterparty across the pipelined key pool."""
        local_api_calls = 0

        async with sem:
            # Step 1: Contract check (eth_getCode != "0x"), cached in Redis
            if chain_l == "ethereum":
                is_contract_cached = self._contract_cache_get(chain_l, cp)
                is_contract_flag: Optional[bool] = is_contract_cached
                if is_contract_flag is None and callable(getattr(pool[0].api, "is_contract", None)):
                    try:
                        raw_check = await self._call_with_pool(
                            pool, rr_state, throttle_gate, "is_contract", cp
                        )
                        if isinstance(raw_check, bool):
                            local_api_calls += 1
                            is_contract_flag = raw_check
                            self._contract_cache_set(chain_l, cp, raw_check)
                    except Exception as exc:
                        logger.debug(f"Hop-2 eth_getCode check failed for {cp}: {exc}")

                if is_contract_flag is True:
                    self._cache_set(
                        chain_l,
                        cp,
                        {"skipped_contract": True, "outgoing_targets": []},
                    )
                    return {
                        "cp": cp,
                        "outgoing_targets": [],
                        "api_calls": local_api_calls,
                        "cache_hit": is_contract_cached is True,
                        "skipped_contract": True,
                        "skipped_high_fanout": False,
                        "scanned": False,
                    }

            # Step 2: Fetch counterparty transactions
            try:
                cp_txs = await self._call_with_pool(
                    pool,
                    rr_state,
                    throttle_gate,
                    "get_transactions",
                    cp,
                    limit=self.tx_limit,
                )
                local_api_calls += 1
            except Exception as exc:
                logger.warning(f"Hop-2 scan failed fetching txs for {cp}: {exc}")
                return {
                    "cp": cp,
                    "outgoing_targets": [],
                    "api_calls": local_api_calls,
                    "cache_hit": False,
                    "skipped_contract": False,
                    "skipped_high_fanout": False,
                    "scanned": False,
                }

        # Step 3: Fan-out filter (treat high-fan-out hubs like VASPs and skip)
        unique_cps: Set[str] = set()
        targets_set: Set[str] = set()
        for tx in cp_txs or []:
            frm = (tx.from_address or "").strip().lower()
            to = (tx.to_address or "").strip().lower()
            if frm and frm != cp and frm not in _SKIP_ADDRESSES:
                unique_cps.add(frm)
            if to and to != cp and to not in _SKIP_ADDRESSES:
                unique_cps.add(to)
            if frm == cp and to and to not in _SKIP_ADDRESSES:
                targets_set.add(to)

        fanout_count = len(unique_cps)
        if self.max_fanout > 0 and fanout_count > self.max_fanout:
            self._cache_set(
                chain_l,
                cp,
                {
                    "skipped_contract": False,
                    "skipped_high_fanout": True,
                    "unique_counterparty_count": fanout_count,
                    "outgoing_targets": [],
                },
            )
            return {
                "cp": cp,
                "outgoing_targets": [],
                "api_calls": local_api_calls,
                "cache_hit": False,
                "skipped_contract": False,
                "skipped_high_fanout": True,
                "scanned": False,
            }

        outgoing_targets = sorted(targets_set)
        self._cache_set(
            chain_l,
            cp,
            {
                "skipped_contract": False,
                "skipped_high_fanout": False,
                "unique_counterparty_count": fanout_count,
                "outgoing_targets": outgoing_targets,
            },
        )
        return {
            "cp": cp,
            "outgoing_targets": outgoing_targets,
            "api_calls": local_api_calls,
            "cache_hit": False,
            "skipped_contract": False,
            "skipped_high_fanout": False,
            "scanned": True,
        }

    async def scan_wallet_hop2_exposure(
        self,
        wallet_address: str,
        chain: str,
        transactions: Sequence[Transaction],
        hop1_exclude: Optional[Iterable[str]] = None,
    ) -> Dict[str, Any]:
        """Expand top-N outgoing counterparties to check hop-2 mixer & sanction exposure."""
        t0 = time.monotonic()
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
                "skipped_contracts": 0,
                "skipped_high_fanout": 0,
                "api_calls": 0,
                "cache_hits": 0,
                "keys_used": 0,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
                "hop2_mixers": [],
                "hop2_sanctioned": [],
            }

        throttle_gate = AdaptiveThrottleGate(window_seconds=3.0, cooldown_seconds=1.0)
        shared_session: Optional[aiohttp.ClientSession] = None
        pool: List[_KeySlot] = []

        # Resolve cache hits synchronously first (0ms, no session needed if all warm)
        cp_results_map: Dict[str, Dict[str, Any]] = {}
        uncached_cps: List[str] = []
        for cp, _ in top_cps:
            hit = self._try_cache_hit(chain_l, cp)
            if hit is not None:
                cp_results_map[cp] = hit
            else:
                uncached_cps.append(cp)

        try:
            if self.api is not None:
                # Caller-injected API (e.g. unit tests)
                rps = (
                    (1.0 / self.min_delay_seconds)
                    if self.min_delay_seconds and self.min_delay_seconds > 0
                    else 1000.0
                )
                pool.append(
                    _KeySlot(
                        key_id="injected-0",
                        api=self.api,
                        limiter=KeyRateLimiter(initial_rps=rps, min_rps=min(0.5, rps), max_rps=rps),
                    )
                )
            elif chain_l == "ethereum":
                keys = self.api_keys if self.api_keys is not None else load_configured_etherscan_keys()
                if not keys:
                    keys = [settings.ETHERSCAN_API_KEY]
                if uncached_cps:
                    connector = aiohttp.TCPConnector(limit=max(16, len(keys) * 4), ttl_dns_cache=300)
                    shared_session = aiohttp.ClientSession(connector=connector)
                primary_key = (settings.ETHERSCAN_API_KEY or "").strip()
                now_mono = time.monotonic()
                for i, key in enumerate(keys):
                    client = EthereumAPI(api_key=key, session=shared_session)
                    client.RATE_LIMIT_RETRIES = 1
                    limiter = KeyRateLimiter(
                        initial_rps=self.key_rps,
                        min_rps=0.5,
                        max_rps=max(self.key_rps, 2.5),
                    )
                    extra = 0.25 if (len(keys) > 1 and key == primary_key) else 0.0
                    limiter._next_allowed = now_mono + (i * 0.025) + extra
                    pool.append(
                        _KeySlot(
                            key_id=f"eth-key-{i}",
                            api=client,
                            limiter=limiter,
                        )
                    )
            else:
                api = BlockchainFactory.create(chain_l)
                rps = (
                    (1.0 / self.min_delay_seconds)
                    if self.min_delay_seconds and self.min_delay_seconds > 0
                    else 2.3
                )
                pool.append(
                    _KeySlot(
                        key_id="default-0",
                        api=api,
                        limiter=KeyRateLimiter(initial_rps=rps, min_rps=0.5, max_rps=max(rps, 2.5)),
                    )
                )

            if uncached_cps:
                # LPT scheduling: dispatch known high-profile/sanctioned addresses
                # first so their larger Etherscan txlist payloads overlap with the
                # remaining fast dispersal-wallet queries instead of forming a tail.
                ordered_uncached = sorted(
                    uncached_cps,
                    key=lambda addr: 0 if addr in sanctions_map else 1,
                )
                rr_state = {"idx": 0}
                sem = asyncio.Semaphore(max(1, len(pool) * 4))
                tasks = [
                    self._expand_counterparty_pooled(
                        chain_l, cp_item, pool, rr_state, throttle_gate, sem
                    )
                    for cp_item in ordered_uncached
                ]
                resolved = await asyncio.gather(*tasks)
                for item in resolved:
                    cp_results_map[item["cp"]] = item
        finally:
            if shared_session is not None and not shared_session.closed:
                await shared_session.close()

        cp_results = [cp_results_map[cp] for cp, _ in top_cps if cp in cp_results_map]

        value_by_cp = {cp: val for cp, val in top_cps}
        api_calls = 0
        cache_hits = 0
        scanned = 0
        skipped_contracts = 0
        skipped_high_fanout = 0

        hop2_mixers: List[Dict[str, Any]] = []
        hop2_sanctioned: List[Dict[str, Any]] = []
        seen_mixer_pairs: Set[Tuple[str, str]] = set()
        seen_sanction_pairs: Set[Tuple[str, str]] = set()

        for item in cp_results:
            cp = item["cp"]
            value_sent = value_by_cp[cp]
            api_calls += item["api_calls"]
            if item["cache_hit"]:
                cache_hits += 1
            if item["skipped_contract"]:
                skipped_contracts += 1
                continue
            if item["skipped_high_fanout"]:
                skipped_high_fanout += 1
                continue
            if not item["scanned"]:
                continue

            scanned += 1
            for dst in item["outgoing_targets"]:
                if dst == self_key or dst == cp:
                    continue

                # Exclude non-mixing governance/token/auxiliary contracts (e.g. TORN Token)
                if chain_l == "ethereum" and is_non_mixing_protocol_contract(dst):
                    continue

                mixer_label = lookup_mixing_contract(dst) if chain_l == "ethereum" else None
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

        elapsed = round(time.monotonic() - t0, 4)
        logger.info(
            f"Hop-2 exposure scan for {wallet_address}: scanned={scanned}/{len(top_cps)} "
            f"(skipped_contracts={skipped_contracts}, skipped_high_fanout={skipped_high_fanout}, "
            f"api_calls={api_calls}, cache_hits={cache_hits}, keys={len(pool)}, "
            f"hop2_mixers={len(hop2_mixers)}, hop2_sanctioned={len(hop2_sanctioned)}, "
            f"elapsed={elapsed:.2f}s)"
        )

        return {
            "scanned": True,
            "top_n": self.top_n,
            "counterparties_considered": len(top_cps),
            "counterparties_scanned": scanned,
            "skipped_contracts": skipped_contracts,
            "skipped_high_fanout": skipped_high_fanout,
            "api_calls": api_calls,
            "cache_hits": cache_hits,
            "keys_used": len(pool),
            "elapsed_seconds": elapsed,
            "hop2_mixers": hop2_mixers,
            "hop2_sanctioned": hop2_sanctioned,
        }
