"""Training-data construction for the behavioral risk model.

The risk engine needs *labelled* wallets to train a supervised model, and
this repository has no analyst-labelled cases (``cases`` is empty). This
module builds a **weakly labelled** dataset from two sources:

Positives (label = 1)
    Addresses present in the sanctions registry (``sanctioned_addresses``).
    Their *behaviour* — velocity, pass-through, counterparty structure — is
    what the model learns from; the sanctions fact itself is never a feature.

Negatives (label = 0)
    Ordinary on-chain addresses that are **not** sanctioned and have **no
    direct sanctioned counterparty**. They are sampled from recent chain
    activity and expanded one hop, which yields a population of typical
    active wallets rather than a hand-picked list.

The label is a proxy, not ground truth. A benign address can still be
involved in laundering, and a sanctioned address can behave innocently. The
model therefore reports a *behavioural similarity to confirmed-risk
entities*, never a determination of guilt, and the risk engine keeps the
deterministic sanctions layer authoritative.

Data hygiene applied while harvesting
-------------------------------------
* Addresses are validated per chain before use. The registry currently
  contains malformed Bitcoin addresses (lower-cased Base58 strings that do
  not decode); those are skipped and counted.
* Negatives are dropped when they transact with a sanctioned address, which
  keeps the negative class free of obvious contamination.
* Wallets with fewer than ``min_transactions`` transactions are dropped —
  the feature extractor treats them as insufficient history anyway.
"""
from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy.orm import Session

from src.blockchain.base import Transaction
from src.blockchain.bitcoin import BitcoinAPI
from src.blockchain.ethereum import EthereumAPI
from src.models import SanctionedAddress
from src.risk.address_validation import validate_address_for_chain
from src.risk.features import (
    FeatureExtractor,
    GraphFeatures,
    WalletFeatures,
    normalize_address,
)
from src.risk.graph_features import GraphFeatureBuilder
from src.risk.supervised import TrainingSample
from src.utils.config import settings
from src.utils.logger import logger
from src.utils.redaction import redact

__all__ = [
    "HarvestedWallet",
    "ProfileBand",
    "TrainingDataHarvester",
    "build_dataset",
    "build_profile_band",
]


@dataclass
class HarvestedWallet:
    """A wallet with its fetched history and weak label."""

    address: str
    chain: str
    transactions: List[Transaction]
    label: int
    label_source: str
    first_seen: datetime
    last_seen: Optional[datetime] = None

    @property
    def n_transactions(self) -> int:
        return len(self.transactions)


@dataclass
class HarvestStats:
    """Counters describing what the harvest actually produced."""

    positives_considered: int = 0
    positives_invalid_address: int = 0
    positives_fetch_failed: int = 0
    positives_too_thin: int = 0
    positives_kept: int = 0
    negatives_considered: int = 0
    negatives_sanctioned: int = 0
    negatives_sanctioned_neighbour: int = 0
    negatives_fetch_failed: int = 0
    negatives_too_thin: int = 0
    # Negatives dropped because their activity profile did not match the
    # positives' — see the matching logic in :meth:`harvest_chain`.
    negatives_profile_mismatch: int = 0
    # Negatives dropped because they were observed in a different period
    # than the positives. Without this filter the two classes barely
    # coexist in time and no causally valid temporal fold can be scored.
    negatives_time_mismatch: int = 0
    negatives_kept: int = 0
    api_errors: int = 0
    rate_limited: int = 0
    # Chains abandoned because the explorer kept answering 429.
    aborted_chains: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class ProfileBand:
    """Acceptance band for the activity profile of a negative sample.

    The negatives must be *comparable* to the positives, otherwise the
    label is not measuring what it claims to measure. A control group
    sampled from the busiest blocks of the chain consists of hyperactive
    wallets whose whole history fits inside a few hours, while the
    sanctioned positives are older, slower entities whose history spans
    months or years. A classifier trained on that pair learns "dormant
    versus busy" — a property of the sampling, not of laundering — and
    every metric it reports is inflated by the artifact.

    This band closes the gap: a candidate negative is only accepted when
    its observed transaction count and history span fall inside the range
    the positives occupy. The band is derived from the positives of the
    same chain and the same run, so it always describes the population the
    model is being trained against.
    """

    def __init__(
        self,
        tx_count: Tuple[float, float],
        span_days: Tuple[float, float],
        sample_size: int = 0,
    ) -> None:
        self.tx_count = tx_count
        self.span_days = span_days
        self.sample_size = sample_size

    def contains(self, tx_count: int, span_days: float) -> bool:
        """True when a candidate profile falls inside the band."""
        lo_tx, hi_tx = self.tx_count
        lo_span, hi_span = self.span_days
        return (
            lo_tx <= tx_count <= hi_tx
            and lo_span <= span_days <= hi_span
        )

    def describe(self) -> Dict[str, Any]:
        """JSON-serializable description for the harvest report."""
        return {
            "sample_size": self.sample_size,
            "transaction_count": {
                "min": round(self.tx_count[0], 4),
                "max": round(self.tx_count[1], 4),
            },
            "history_span_days": {
                "min": round(self.span_days[0], 4),
                "max": round(self.span_days[1], 4),
            },
        }


class TimeBand:
    """Acceptance band for *when* a negative sample was observed.

    The activity-profile band makes a negative comparable to the positives
    in how much it does; this band makes it comparable in *when* it was
    observed. Both are needed. The sanctioned positives are old entities
    whose history spans years, while ambient control addresses are drawn
    from the newest blocks and are minutes old. A model trained on that
    pair can score a wallet's age perfectly and learn nothing about
    laundering — and, worse, the two classes barely coexist on the
    timeline, so no causally valid temporal fold can be built at all: the
    evaluator would have to train on 2026 wallets to score 2018 ones.

    The band is derived from the positives' own first-seen times, so it
    always describes the period the positives were observed in.
    """

    def __init__(
        self,
        first_seen: Tuple[datetime, datetime],
        sample_size: int = 0,
    ) -> None:
        self.first_seen = first_seen
        self.sample_size = sample_size

    def contains(self, first_seen: Optional[datetime]) -> bool:
        """True when a candidate was first observed inside the band."""
        if first_seen is None:
            return False
        low, high = self.first_seen
        return low <= first_seen <= high

    def describe(self) -> Dict[str, Any]:
        """JSON-serializable description for the harvest report."""
        return {
            "sample_size": self.sample_size,
            "first_seen": {
                "min": self.first_seen[0].isoformat(),
                "max": self.first_seen[1].isoformat(),
            },
        }


def build_time_band(
    first_seens: Sequence[datetime],
    lower: float = 0.0,
    upper: float = 1.0,
) -> TimeBand:
    """Build the temporal acceptance band from the positives.

    The band spans the **whole** period the positives were observed in by
    default. A control wallet observed outside that period is not a
    control for them: it is either from the future, which makes a
    causally valid temporal fold impossible, or from a period the
    positives never occupied, which reintroduces exactly the age imbalance
    the activity-profile band exists to remove. The quantile arguments
    exist for callers that want a stricter band.

    Args:
        first_seens: First-observed timestamps of the positive samples.
        lower: Lower quantile of the band.
        upper: Upper quantile of the band.
    """
    ordered = sorted(first_seens)
    if not ordered:
        epoch = datetime(1970, 1, 1)
        return TimeBand(first_seen=(epoch, epoch), sample_size=0)
    return TimeBand(
        first_seen=(
            ordered[max(0, int((len(ordered) - 1) * lower))],
            ordered[min(len(ordered) - 1, int((len(ordered) - 1) * upper))],
        ),
        sample_size=len(ordered),
    )


def _activity_profile(transactions: Sequence[Transaction]) -> Tuple[int, float]:
    """Observed ``(transaction_count, history_span_days)`` of a wallet.

    The span is measured over the transactions that were actually fetched,
    which is exactly what the feature extractor sees — a wallet whose last
    sixty transactions all happened this morning has a short history window
    no matter how old the wallet itself is.
    """
    timestamps = [_as_naive_utc(tx.timestamp) for tx in transactions]
    timestamps = [t for t in timestamps if t is not None]
    if len(timestamps) < 2:
        return len(transactions), 0.0
    span = (max(timestamps) - min(timestamps)).total_seconds() / 86400.0
    return len(transactions), max(0.0, span)


def _quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated quantile of ``values``."""
    ordered = sorted(float(v) for v in values)
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * q
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def build_profile_band(
    profiles: Sequence[Tuple[int, float]],
    lower: float = 0.10,
    upper: float = 0.90,
) -> ProfileBand:
    """Build the acceptance band from the positives' activity profiles.

    Args:
        profiles: ``(transaction_count, history_span_days)`` pairs of the
            positive samples.
        lower: Lower quantile of the band.
        upper: Upper quantile of the band.
    """
    tx_counts = [p[0] for p in profiles]
    spans = [p[1] for p in profiles]
    return ProfileBand(
        tx_count=(_quantile(tx_counts, lower), _quantile(tx_counts, upper)),
        span_days=(_quantile(spans, lower), _quantile(spans, upper)),
        sample_size=len(profiles),
    )


def _as_naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Normalize a timestamp to naive UTC.

    The chain clients are inconsistent — Etherscan timestamps are naive
    local time, BlockCypher timestamps are timezone-aware — and the
    walk-forward split sorts samples by timestamp, so they must be
    comparable.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class TrainingDataHarvester:
    """Fetches wallet histories and assembles weakly labelled samples.

    Args:
        db: Database session for the sanctions registry.
        chains: Chains to harvest. Only ``bitcoin`` and ``ethereum`` have
            usable explorers configured in this deployment.
        max_positive_per_chain: Cap on positive samples per chain.
        max_negative_per_chain: Cap on negative samples per chain.
        tx_limit: Transactions fetched per wallet.
        min_transactions: Minimum transactions for a wallet to be usable.
        concurrency: Maximum simultaneous API requests.
    """

    def __init__(
        self,
        db: Session,
        chains: Sequence[str] = ("ethereum",),
        max_positive_per_chain: int = 200,
        max_negative_per_chain: int = 250,
        tx_limit: int = 250,
        min_transactions: int = 10,
        concurrency: int = 4,
    ) -> None:
        self.db = db
        self.chains = [c.lower() for c in chains]
        self.max_positive_per_chain = int(max_positive_per_chain)
        self.max_negative_per_chain = int(max_negative_per_chain)
        self.tx_limit = int(tx_limit)
        self.min_transactions = int(min_transactions)
        self.concurrency = int(max(1, concurrency))

        # Per-chain request pacing. The two free explorer tiers have very
        # different limits: Etherscan's free tier allows five calls per
        # second per IP, BlockCypher's starts answering 429 almost at once.
        # Four concurrent Etherscan requests put the harvester well over
        # that limit — the excess does not slow anything down, it just
        # burns the quota on retries — so the Ethereum concurrency is
        # capped and paced to stay under it.
        self.chain_concurrency: Dict[str, int] = {
            "ethereum": max(1, min(self.concurrency, 2)),
            "bitcoin": 1,
            "tron": 1,
        }
        self.chain_delay: Dict[str, float] = {
            "ethereum": 0.35,
            "bitcoin": 1.0,
            "tron": 0.5,
        }
        self.rate_limit_backoff = 5.0
        # How many candidate addresses are considered per negative that is
        # actually kept. Profile matching rejects most fresh wallets, so
        # the candidate pool has to be considerably larger than the target
        # sample size — and the temporal band rejects the freshest ones as
        # well, which widens the gap further.
        self.negative_candidate_factor = 8
        # Circuit breaker: when a chain's explorer keeps answering 429 the
        # remaining addresses would each cost a full backoff cycle, which
        # turns a quota exhaustion into hours of waiting. After this many
        # consecutive rate-limited wallets the chain is abandoned and the
        # samples collected so far are kept.
        self.rate_limit_abort_threshold = 6

        self.extractor = FeatureExtractor()
        self.graph_builder = GraphFeatureBuilder(db)
        self.stats = HarvestStats()

        self._sanctioned: Dict[str, Set[str]] = {}
        self._apis: Dict[str, Any] = {}
        self._consecutive_rate_limits: Dict[str, int] = {}
        self._aborted_chains: Set[str] = set()
        # The acceptance band derived from each chain's positives, kept for
        # the harvest report.
        self.profile_bands: Dict[str, ProfileBand] = {}
        # The temporal acceptance band derived from each chain's
        # positives, kept for the harvest report.
        self.time_bands: Dict[str, TimeBand] = {}
        # Internal toggle: when True, Ethereum candidate discovery uses
        # lightweight txlist-only fetches instead of full 3-call history.
        self._lightweight_fetch: bool = False

    # -- registries ---------------------------------------------------------

    def sanctioned_addresses(self, chain: str) -> Set[str]:
        """Normalized sanctioned addresses for ``chain``."""
        if chain not in self._sanctioned:
            rows = (
                self.db.query(SanctionedAddress.address)
                .filter(SanctionedAddress.chain == chain)
                .all()
            )
            self._sanctioned[chain] = {
                normalize_address(r[0]) for r in rows if r and r[0]
            }
        return self._sanctioned[chain]

    def api_for(self, chain: str):
        """Return a chain API client for ``chain``."""
        if chain not in self._apis:
            if chain == "bitcoin":
                self._apis[chain] = BitcoinAPI()
            elif chain == "ethereum":
                self._apis[chain] = EthereumAPI()
            else:
                raise ValueError(f"Unsupported chain for harvesting: {chain}")
        return self._apis[chain]

    @staticmethod
    def _valid_address(
        chain: str, address: str, canonical: Optional[str] = None
    ) -> bool:
        """Per-chain address validation.

        Bitcoin and Tron addresses are stored lower-cased, which destroys
        their case-sensitive checksum, so only the structure can be checked
        on the stored form. When the original casing is known
        (``canonical``) the full checksum validation applies instead, and
        the canonical form is what the chain API is called with.
        Ethereum addresses are fully verifiable.
        """
        return validate_address_for_chain(address, chain, canonical=canonical)

    # -- fetching -----------------------------------------------------------

    async def fetch_transactions(
        self,
        chain: str,
        address: str,
        limit: Optional[int] = None,
        max_attempts: int = 4,
        full_history: bool = True,
    ) -> Optional[List[Transaction]]:
        """Fetch a wallet's transactions. Returns ``None`` on failure.

        Rate limits (HTTP 429) are retried with exponential backoff — the
        free tiers of both explorers are strict, and a 429 must not be
        mistaken for "this address has no transactions".

        When a chain's explorer answers 429 for several wallets in a row
        the quota for that tier is exhausted; the chain is then abandoned
        (see :attr:`rate_limit_abort_threshold`) instead of burning a
        backoff cycle per remaining address.
        """
        if chain in self._aborted_chains:
            self.stats.rate_limited += 1
            return None

        api = self.api_for(chain)
        delay = self.chain_delay[chain]
        for attempt in range(max_attempts):
            try:
                use_full = full_history and not self._lightweight_fetch
                if use_full and chain == "ethereum" and hasattr(api, "get_full_history"):
                    txs = await api.get_full_history(
                        address,
                        tx_limit=limit or self.tx_limit,
                        internal_limit=150,
                        erc20_limit=150,
                    )
                else:
                    txs = await api.get_transactions(
                        address, limit=limit or self.tx_limit
                    )
                self._consecutive_rate_limits[chain] = 0
                return list(txs or [])
            except Exception as exc:
                if self._is_rate_limit(exc):
                    wait = self.rate_limit_backoff * (2 ** attempt)
                    logger.debug(
                        f"Rate limited on {chain}/{address} "
                        f"(attempt {attempt + 1}/{max_attempts}); waiting {wait:.1f}s"
                    )
                    await asyncio.sleep(wait)
                    continue
                self.stats.api_errors += 1
                logger.debug(f"Failed to fetch {chain}/{address}: {redact(str(exc))}")
                return None
            await asyncio.sleep(delay)
        self.stats.rate_limited += 1
        self._note_rate_limit(chain)
        return None

    @staticmethod
    def _is_rate_limit(exc: Exception) -> bool:
        """True when ``exc`` means "you are being rate limited".

        The two explorers report a rate limit in different ways:

        * BlockCypher answers HTTP 429, and ``aiohttp`` puts the status on
          the exception as ``status``.
        * Etherscan usually answers **HTTP 200** with a body saying
          ``"Max rate limit reached"``, which its client turns into a
          :class:`BlockchainAPIError` whose message reads
          ``"rate limit exceeded: ..."`` — no status code anywhere.

        Both have to be recognised, otherwise a throttled chain grinds
        through every remaining address instead of being abandoned.
        """
        status = getattr(exc, "status", None) or getattr(exc, "http_status", None)
        if status == 429:
            return True
        message = str(exc).lower()
        return (
            "429" in message
            or "too many requests" in message
            or "rate limit" in message
            or "max rate limit" in message
        )

    def _note_rate_limit(self, chain: str) -> None:
        """Track consecutive rate limits and abort a chain that is throttled.

        The free explorer tiers quota per IP, so once a chain starts
        answering 429 every further request will fail too. Waiting out a
        backoff cycle for each remaining address would cost hours and
        produce nothing, so the chain is dropped and the samples gathered
        so far are kept.
        """
        count = self._consecutive_rate_limits.get(chain, 0) + 1
        self._consecutive_rate_limits[chain] = count
        if count >= self.rate_limit_abort_threshold:
            self._aborted_chains.add(chain)
            if chain not in self.stats.aborted_chains:
                self.stats.aborted_chains.append(chain)
            logger.warning(
                f"Abandoning {chain} harvest: {count} consecutive rate limits "
                f"(HTTP 429) from the explorer. Samples collected so far "
                f"are kept; re-run later to top up this chain."
            )

    async def _fetch_many(
        self,
        chain: str,
        addresses: Sequence[str],
        limit: Optional[int] = None,
        fail_stat: Optional[str] = None,
    ) -> Dict[str, List[Transaction]]:
        """Fetch several wallets concurrently, keeping only the successes.

        Args:
            chain: Chain to query.
            addresses: Wallet addresses to fetch.
            limit: Transactions per wallet. Defaults to the harvest limit.
            fail_stat: Name of the :class:`HarvestStats` counter to
                increment for every wallet that could not be fetched. The
                failure is otherwise invisible: the address simply does not
                appear in the result.
        """
        semaphore = asyncio.Semaphore(self.chain_concurrency[chain])
        delay = self.chain_delay[chain]

        async def one(address: str) -> Tuple[str, Optional[List[Transaction]]]:
            async with semaphore:
                txs = await self.fetch_transactions(chain, address, limit)
                await asyncio.sleep(delay)
                return address, txs

        results = await asyncio.gather(*(one(a) for a in addresses))
        succeeded: Dict[str, List[Transaction]] = {}
        for address, txs in results:
            if txs is None:
                if fail_stat:
                    setattr(self.stats, fail_stat, getattr(self.stats, fail_stat) + 1)
                continue
            succeeded[address] = txs
        return succeeded

    # -- positives ----------------------------------------------------------

    def candidate_positives(self, chain: str) -> List[str]:
        """Sanctioned addresses for ``chain`` that pass format validation.

        The chain API must be called with the *canonical* (original-cased)
        address: Bitcoin and Tron are Base58, so the lower-cased lookup key
        in the registry is rejected by the explorers and cannot be
        checksum-verified. ``address_canonical`` holds the original casing
        when it is known; the lower-cased ``address`` is only used as a
        fallback.
        """
        rows = (
            self.db.query(
                SanctionedAddress.address, SanctionedAddress.address_canonical
            )
            .filter(SanctionedAddress.chain == chain)
            .all()
        )
        candidates: List[str] = []
        seen: Set[str] = set()
        for address, canonical in rows:
            if not address and not canonical:
                continue
            usable = (canonical or "").strip() or address
            self.stats.positives_considered += 1
            if not self._valid_address(chain, address, canonical):
                self.stats.positives_invalid_address += 1
                continue
            key = normalize_address(usable)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(usable)
        return candidates

    # -- negatives ----------------------------------------------------------

    async def ambient_candidates(self, chain: str) -> List[str]:
        """Sample ordinary addresses from recent chain activity.

        Two rounds: addresses seen in the newest blocks, then their direct
        counterparties. Both rounds are filtered for validity.

        The counterparties come **first**. An address that appears in the
        newest block is usually a wallet that was created minutes ago, and
        its whole observed history fits inside a single hour. The sanctioned
        positives are the opposite: older entities whose history spans
        months. Harvesting the fresh addresses first fills the negative
        class with wallets that are trivially separable from the positives
        on nothing but age, which inflates every downstream metric. The
        counterparties of those addresses are established wallets, so trying
        them first is what puts the two classes on comparable footing.
        """
        api = self.api_for(chain)
        seeds: List[str] = []
        try:
            if chain == "ethereum":
                seeds = await self._ethereum_block_addresses()
            elif chain == "bitcoin":
                seeds = await self._bitcoin_block_addresses()
        except Exception as exc:
            self.stats.api_errors += 1
            logger.warning(
                f"Could not sample ambient addresses for {chain}: {redact(str(exc))}"
            )
            seeds = []

        seeds = [a for a in seeds if a and self._valid_address(chain, a)]
        if not seeds:
            return []

        # Expand one hop: the counterparties of ambient addresses are far more
        # representative than the addresses themselves.
        prev = self._lightweight_fetch
        self._lightweight_fetch = True
        try:
            fetched = await self._fetch_many(chain, seeds[:40], limit=25)
        finally:
            self._lightweight_fetch = prev
        expanded: List[str] = []
        for txs in fetched.values():
            for tx in txs:
                for addr in (tx.from_address, tx.to_address):
                    if addr and addr.lower() != "unknown":
                        expanded.append(addr)

        combined = expanded + seeds
        valid: List[str] = []
        seen: Set[str] = set()
        for addr in combined:
            key = normalize_address(addr)
            if key in seen or not self._valid_address(chain, addr):
                continue
            seen.add(key)
            valid.append(addr)
        return valid

    async def _ethereum_block_addresses(self) -> List[str]:
        """Addresses appearing in the most recent Ethereum blocks."""
        import aiohttp

        api = self.api_for("ethereum")
        addresses: List[str] = []
        async with aiohttp.ClientSession() as session:
            for offset in range(0, 3):
                tag = "latest" if offset == 0 else f"latest-{offset}"
                params = {
                    "chainid": api.chain_id,
                    "apikey": api.api_key,
                    "module": "proxy",
                    "action": "eth_getBlockByNumber",
                    "tag": tag,
                    "boolean": "true",
                }
                try:
                    async with session.get(
                        api.base_url, params=params,
                        timeout=aiohttp.ClientTimeout(total=30),
                    ) as response:
                        data = await response.json(content_type=None)
                except Exception as exc:
                    logger.debug(
                        f"Etherscan block fetch failed ({tag}): {redact(str(exc))}"
                    )
                    continue
                result = data.get("result")
                if not isinstance(result, dict):
                    continue
                for tx in result.get("transactions") or []:
                    for key in ("from", "to"):
                        value = tx.get(key)
                        if isinstance(value, str) and value.startswith("0x"):
                            addresses.append(value)
        return addresses

    async def _bitcoin_block_addresses(self) -> List[str]:
        """Addresses appearing in the most recent Bitcoin block."""
        import aiohttp

        api = self.api_for("bitcoin")
        addresses: List[str] = []
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{api.base_url}/txs",
                    params={"limit": "100", "token": api.api_key},
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as response:
                    data = await response.json(content_type=None)
        except Exception as exc:
            logger.debug(f"BlockCypher block fetch failed: {redact(str(exc))}")
            return addresses

        if isinstance(data, list):
            for tx in data:
                for entry in tx.get("inputs", []) + tx.get("outputs", []):
                    for address in entry.get("addresses", []) or []:
                        addresses.append(address)
        return addresses

    # -- assembly -----------------------------------------------------------

    def _counterparties(
        self, chain: str, wallet: str, txs: Sequence[Transaction]
    ) -> Set[str]:
        wallet_key = normalize_address(wallet, chain)
        out: Set[str] = set()
        for tx in txs:
            for addr in (tx.from_address, tx.to_address):
                key = normalize_address(addr, chain)
                if key and key != wallet_key:
                    out.add(key)
        return out

    async def historical_candidates(
        self,
        chain: str,
        positives: Sequence[HarvestedWallet],
        max_per_positive: int = 4,
        max_total: int = 400,
    ) -> List[str]:
        """Control addresses from the same era as the positives.

        Ambient addresses come from the newest blocks, so they are young:
        minutes or hours old, with a history that fits inside a single
        session. The sanctioned positives are the opposite — old entities
        whose history spans months or years. Harvesting one group from
        "now" and the other from "years ago" produces a dataset whose two
        classes barely coexist in time, which makes a causally valid
        temporal evaluation impossible.

        This method builds the control group from the *transaction graph of
        the positives themselves*, two hops out:

        1. The direct counterparties of each positive are collected. They
           are contaminated by definition — they transacted with a
           sanctioned address — so they can never be negatives.
        2. Their own counterparties are collected instead. Those wallets
           never touched a sanctioned address directly, but they were
           active in the same period as the positive, so they are the
           right vintage of control.

        The result is a pool of era-matched candidates that still has to
        pass the activity-profile band and the contamination filter.

        Args:
            chain: Chain to harvest.
            positives: The positives already harvested for this chain.
            max_per_positive: How many direct counterparties to expand per
                positive. Keeps the extra API spend bounded.
            max_total: Cap on the number of addresses returned.

        Returns:
            Candidate addresses, most era-relevant first.
        """
        sanctioned = self.sanctioned_addresses(chain)
        positive_keys = {
            normalize_address(wallet.address, chain) for wallet in positives
        }

        # -- one hop: the contaminated neighbours ----------------------------
        neighbours: List[str] = []
        neighbour_keys: Set[str] = set()
        for wallet in positives:
            peers = self._counterparties(chain, wallet.address, wallet.transactions)
            peers = {
                peer
                for peer in peers
                if peer not in sanctioned and peer not in positive_keys
            }
            if not peers:
                continue
            # Deterministic spread over the peer set so the sample is not
            # biased towards whichever addresses happen to sort first.
            ordered = sorted(peers)
            step = max(1, len(ordered) // max(1, max_per_positive))
            for peer in ordered[::step][:max_per_positive]:
                if peer in neighbour_keys:
                    continue
                neighbour_keys.add(peer)
                neighbours.append(peer)
                if len(neighbours) >= max_total:
                    break
            if len(neighbours) >= max_total:
                break

        if not neighbours:
            return []

        # -- two hops: the era-matched candidates ----------------------------
        prev = self._lightweight_fetch
        self._lightweight_fetch = True
        try:
            fetched = await self._fetch_many(chain, neighbours, limit=25)
        finally:
            self._lightweight_fetch = prev
        candidates: List[str] = []
        seen: Set[str] = set()
        for address, txs in fetched.items():
            for tx in txs:
                for addr in (tx.from_address, tx.to_address):
                    key = normalize_address(addr, chain)
                    if (
                        not key
                        or key in seen
                        or key in sanctioned
                        or key in positive_keys
                        or key in neighbour_keys
                    ):
                        continue
                    if not self._valid_address(chain, addr):
                        continue
                    seen.add(key)
                    candidates.append(addr)
                    if len(candidates) >= max_total:
                        return candidates
        return candidates

    async def harvest_chain(self, chain: str) -> List[HarvestedWallet]:
        """Harvest labelled wallets for one chain."""
        harvested: List[HarvestedWallet] = []
        sanctioned = self.sanctioned_addresses(chain)

        # -- positives -------------------------------------------------------
        positive_candidates = self.candidate_positives(chain)
        positives = await self._fetch_many(
            chain,
            positive_candidates[: self.max_positive_per_chain],
            fail_stat="positives_fetch_failed",
        )
        for address, txs in positives.items():
            if len(txs) < self.min_transactions:
                self.stats.positives_too_thin += 1
                continue
            timestamps = [_as_naive_utc(tx.timestamp) for tx in txs]
            timestamps = [t for t in timestamps if t is not None]
            first_seen = min(timestamps) if timestamps else _as_naive_utc(datetime.now(timezone.utc))
            last_seen = max(timestamps) if timestamps else first_seen
            harvested.append(
                HarvestedWallet(
                    address=address,
                    chain=chain,
                    transactions=txs,
                    label=1,
                    label_source="sanctions_registry",
                    first_seen=first_seen,
                    last_seen=last_seen,
                )
            )
            self.stats.positives_kept += 1

        # -- negatives -------------------------------------------------------
        # The negatives are a *control group*: they have to be comparable to
        # the positives on everything except the label, otherwise the model
        # learns the sampling rather than the risk signal. The band below is
        # derived from this chain's positives and gates every candidate.
        band = build_profile_band(
            [_activity_profile(w.transactions) for w in harvested if w.label == 1]
        )
        time_band = build_time_band(
            [w.first_seen for w in harvested if w.label == 1]
        )

        # The control group is drawn from the positives' own era first, and
        # only then from ambient activity. Ambient wallets are young — the
        # newest blocks — so a control group made only of them does not
        # coexist in time with the positives and no causally valid
        # temporal fold can be scored on the result.
        ambient = await self.historical_candidates(
            chain, [w for w in harvested if w.label == 1]
        )
        ambient += await self.ambient_candidates(chain)
        # Matching rejects most fresh wallets, so considerably more
        # candidates are considered than the number of negatives kept.
        budget = min(
            len(ambient),
            self.max_negative_per_chain * self.negative_candidate_factor,
        )
        kept_negatives = 0
        batch_size = max(50, self.max_negative_per_chain)
        for offset in range(0, budget, batch_size):
            if kept_negatives >= self.max_negative_per_chain:
                break
            batch = ambient[offset : offset + batch_size]
            fetched = await self._fetch_many(
                chain, batch, fail_stat="negatives_fetch_failed"
            )
            if not fetched:
                # Nothing came back for a whole batch — the explorer is
                # throttling or broken. Stop rather than burn the quota.
                logger.warning(
                    f"No negative candidate could be fetched for {chain} "
                    f"(batch starting at {offset}); ending the negative "
                    "harvest for this chain."
                )
                break
            for address, txs in fetched.items():
                if kept_negatives >= self.max_negative_per_chain:
                    break
                self.stats.negatives_considered += 1
                key = normalize_address(address, chain)
                if key in sanctioned:
                    self.stats.negatives_sanctioned += 1
                    continue
                if len(txs) < self.min_transactions:
                    self.stats.negatives_too_thin += 1
                    continue
                # Contamination filter: a "benign" wallet that transacts directly
                # with a sanctioned address is not a clean negative.
                neighbours = self._counterparties(chain, address, txs)
                if neighbours & sanctioned:
                    self.stats.negatives_sanctioned_neighbour += 1
                    continue
                # Matched control: the candidate must look like the
                # positives on observed activity, or it is not a usable
                # negative.
                tx_count, span_days = _activity_profile(txs)
                if not band.contains(tx_count, span_days):
                    self.stats.negatives_profile_mismatch += 1
                    continue
                timestamps = [_as_naive_utc(tx.timestamp) for tx in txs]
                timestamps = [t for t in timestamps if t is not None]
                first_seen = min(timestamps) if timestamps else _as_naive_utc(datetime.now(timezone.utc))
                last_seen = max(timestamps) if timestamps else first_seen
                # Matched control in time as well: a control observed in a
                # different period than the positives would leave the two
                # classes unable to coexist on one timeline.
                if not time_band.contains(first_seen):
                    self.stats.negatives_time_mismatch += 1
                    continue
                harvested.append(
                    HarvestedWallet(
                        address=address,
                        chain=chain,
                        transactions=txs,
                        label=0,
                        label_source="ambient_matched_control",
                        first_seen=first_seen,
                        last_seen=last_seen,
                    )
                )
                kept_negatives += 1
                self.stats.negatives_kept += 1

        logger.info(
            f"Harvested {chain}: {kept_negatives} matched negatives "
            f"({self.stats.negatives_profile_mismatch} rejected as "
            f"profile mismatches), {self.stats.positives_kept} positives so far"
        )
        self.profile_bands[chain] = band
        self.time_bands[chain] = time_band
        return harvested

    async def harvest(self) -> List[HarvestedWallet]:
        """Harvest every configured chain."""
        all_wallets: List[HarvestedWallet] = []
        for chain in self.chains:
            try:
                all_wallets.extend(await self.harvest_chain(chain))
            except Exception as exc:
                self.stats.api_errors += 1
                logger.error(f"Harvest failed for {chain}: {redact(str(exc))}")
        return all_wallets

    # -- features -----------------------------------------------------------

    def to_samples(
        self, wallets: Sequence[HarvestedWallet]
    ) -> List[TrainingSample]:
        """Extract features and build labelled training samples."""
        samples: List[TrainingSample] = []
        for wallet in wallets:
            graph = self.graph_builder.build(
                wallet_address=wallet.address,
                chain=wallet.chain,
                transactions=wallet.transactions,
            )
            features = self.extractor.extract(
                wallet_address=wallet.address,
                chain=wallet.chain,
                transactions=wallet.transactions,
                graph_features=graph,
            )
            samples.append(
                TrainingSample(
                    wallet_address=wallet.address,
                    chain=wallet.chain,
                    label=wallet.label,
                    first_seen=wallet.first_seen,
                    features=features,
                    label_source=wallet.label_source,
                    last_seen=wallet.last_seen,
                )
            )
        return samples


async def build_dataset(
    db: Session,
    chains: Sequence[str] = ("ethereum", "bitcoin"),
    max_positive_per_chain: int = 120,
    max_negative_per_chain: int = 200,
    tx_limit: int = 100,
    min_transactions: Optional[int] = None,
    concurrency: int = 4,
) -> Tuple[List[TrainingSample], Dict[str, Any]]:
    """Harvest a weakly labelled dataset.

    Returns:
        ``(samples, report)`` where ``report`` contains the harvest
        statistics and a label breakdown.
    """
    harvester = TrainingDataHarvester(
        db=db,
        chains=chains,
        max_positive_per_chain=max_positive_per_chain,
        max_negative_per_chain=max_negative_per_chain,
        tx_limit=tx_limit,
        min_transactions=(
            settings.ML_MIN_TRANSACTIONS
            if min_transactions is None
            else min_transactions
        ),
        concurrency=concurrency,
    )
    wallets = await harvester.harvest()
    samples = harvester.to_samples(wallets)

    breakdown: Dict[str, Dict[str, int]] = {}
    for sample in samples:
        bucket = breakdown.setdefault(sample.chain, {"positive": 0, "negative": 0})
        bucket["positive" if sample.label else "negative"] += 1

    report = {
        "n_samples": len(samples),
        "label_breakdown": breakdown,
        "harvest_stats": harvester.stats.to_dict(),
        "profile_bands": {
            chain: band.describe() for chain, band in harvester.profile_bands.items()
        },
        "time_bands": {
            chain: band.describe() for chain, band in harvester.time_bands.items()
        },
    }
    return samples, report
