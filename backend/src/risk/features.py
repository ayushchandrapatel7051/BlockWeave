"""
Behavioral feature engineering for wallet risk intelligence.

This module turns a wallet's raw transaction history (a list of
``src.blockchain.base.Transaction`` objects) into a typed, deterministic
``WalletFeatures`` record. Those features are *measurements only* — they are
consumed by the unsupervised anomaly model (``src.risk.ml_scoring``). A high
value for any single feature is NOT, on its own, an indicator of illicit
activity; interpretation is left to the model + investigator.

Design notes
------------
* Concepts are kept separate on purpose. This module knows nothing about
  the sanctioned-address database (see ``src.risk.intelligence``) and never
  folds a sanctions hit into the behavioral feature vector.
* ``GraphFeatures`` is an *extension point only*. Graph-derived features are
  handled by another team and are intentionally left as ``None`` (meaning
  "not available yet") rather than ``0`` (which is a measured value). The
  current pipeline works fine when ``GraphFeatures`` is absent.
* Every feature has a documented, division-by-zero-safe definition and never
  returns ``NaN`` or ``inf``.

Address normalization
----------------------
The rest of the application stores and queries sanctioned/VASP addresses
lower-cased (see ``src.risk.sanctions`` and ``scripts/import_sanctions.py``).
To stay consistent with that convention — which is what makes cross-module
lookups line up — we normalize with ``.strip().lower()`` here too. NOTE:
lower-casing is safe for hex/EVM addresses but is a lossy operation for
case-sensitive Base58 chains (Bitcoin, Tron). We follow the repository's
existing convention deliberately; if the storage convention changes, update
``normalize_address`` in one place.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from src.blockchain.base import Transaction
from src.utils.config import settings

# ---------------------------------------------------------------------------
# Canonical model feature order.
#
# This is the single source of truth for which behavioral features feed the
# Isolation Forest and in what order. ``ml_scoring`` imports this list so the
# training vector and the prediction vector can never drift apart.
#
# NOTE (Phase 3): ``largest_outflow_ratio`` was intentionally REMOVED from the
# ML feature vector. Feature validation
# (``docs/risk_feature_validation.md``) showed it was unavailable for ~52% of
# real sampled wallets (receive-only wallets have no outflow), making it more
# often absent than present. The underlying value is still COMPUTED and kept
# on ``WalletFeatures.largest_outflow_ratio`` for future reporting/graph work,
# but it is deliberately NOT part of ``MODEL_FEATURES`` and never reaches the
# Isolation Forest.
# ---------------------------------------------------------------------------
MODEL_FEATURES: List[str] = [
    # Transaction statistics
    "transaction_count",
    "total_volume",
    "avg_tx_value",
    "median_tx_value",
    "std_tx_value",
    "max_tx_value",
    # Temporal / activity
    "active_days",
    "wallet_age_days",
    "avg_time_between_tx",
    "tx_velocity_per_hour",
    "burst_frequency",
    # Flow / pattern
    "in_out_ratio",
    "largest_inflow_ratio",
    "repeated_amount_ratio",
    "rapid_pass_through_ratio",
    "unique_counterparties",
]

# Features whose magnitude is heavy-tailed across real wallets and which
# therefore benefit from a log1p transform before model training/prediction.
# The remaining features are already bounded in [0, 1] and are left as-is.
# ``ml_scoring`` reads this set so the transform is applied identically at
# train and predict time.
LOG_TRANSFORM_FEATURES = frozenset(
    {
        "transaction_count",
        "total_volume",
        "avg_tx_value",
        "median_tx_value",
        "std_tx_value",
        "max_tx_value",
        "active_days",
        "wallet_age_days",
        "avg_time_between_tx",
        "tx_velocity_per_hour",
        "unique_counterparties",
    }
)

# Evidence-quality tiers. Kept here so every layer uses the same vocabulary.
EVIDENCE_HIGH = "high"              # verified sanctioned-address match
EVIDENCE_BEHAVIORAL = "behavioral"  # anomaly relative to the ML baseline
EVIDENCE_LIMITED = "limited"        # insufficient data for a confident call

# Sentinel counterparty strings emitted by the blockchain API layer when an
# address cannot be resolved (see ``blockchain/bitcoin.py`` and
# ``blockchain/tron.py``, which use "unknown"). These are NOT real addresses
# and must not be counted as distinct counterparties. Compared after
# normalization (lower-cased).
_NON_COUNTERPARTY_SENTINELS = frozenset({"unknown"})


def normalize_address(address: Optional[str], chain: Optional[str] = None) -> str:
    """Normalize an address consistently with the rest of the application.

    We mirror the existing storage convention (lower-cased, whitespace
    trimmed). ``chain`` is accepted for future chain-specific rules but is
    unused today. Returns an empty string for ``None``/empty input.
    """
    if not address:
        return ""
    return address.strip().lower()


@dataclass
class GraphFeatures:
    """Optional transaction-graph features — EXTENSION POINT ONLY.

    These are produced by the graph/Neo4j team in a later phase. They are NOT
    calculated in this module and are NOT part of the behavioral model vector
    yet. ``None`` means "not available yet"; ``0`` would (incorrectly) mean a
    measured value of zero, so we default everything to ``None``.

    When graph features become available, an instance can be attached to
    ``WalletFeatures.graph`` and threaded into the risk pipeline without any
    redesign.
    """

    in_degree: Optional[int] = None
    out_degree: Optional[int] = None
    risky_neighbor_count: Optional[int] = None
    vasp_neighbor_count: Optional[int] = None
    min_hop_to_risky_address: Optional[int] = None
    risky_volume_ratio: Optional[float] = None

    def is_available(self) -> bool:
        """True if any graph feature has actually been populated."""
        return any(v is not None for v in asdict(self).values())


@dataclass
class WalletFeatures:
    """Typed, deterministic behavioral feature record for a single wallet.

    All numeric fields are guaranteed finite (no ``NaN``/``inf``). Raw values
    are preserved verbatim for explanations — the model applies its own
    transforms on a copy, so interpretability is never destroyed.
    """

    wallet_address: str
    chain: str

    # Transaction statistics
    transaction_count: int = 0
    total_volume: float = 0.0
    avg_tx_value: float = 0.0
    median_tx_value: float = 0.0
    std_tx_value: float = 0.0
    max_tx_value: float = 0.0

    # Temporal / activity
    active_days: int = 0
    wallet_age_days: float = 0.0
    avg_time_between_tx: float = 0.0
    tx_velocity_per_hour: float = 0.0
    burst_frequency: float = 0.0

    # Flow / pattern
    in_out_ratio: float = 0.5
    largest_inflow_ratio: float = 0.0
    # largest_outflow_ratio: still COMPUTED for reporting/future graph work,
    # but intentionally NOT in MODEL_FEATURES (removed in Phase 3 — unavailable
    # for ~52% of real wallets). Never reaches the Isolation Forest.
    largest_outflow_ratio: float = 0.0
    repeated_amount_ratio: float = 0.0
    rapid_pass_through_ratio: float = 0.0
    unique_counterparties: int = 0

    # Data-quality metadata (NOT model features)
    data_completeness: float = 0.0        # 0..1 heuristic
    sufficient_history: bool = False      # >= configured minimum transactions
    incomplete_features: List[str] = field(default_factory=list)

    # Optional graph extension point (not computed here)
    graph: Optional[GraphFeatures] = None

    def model_vector(self) -> List[float]:
        """Return raw feature values in canonical ``MODEL_FEATURES`` order."""
        return [float(getattr(self, name)) for name in MODEL_FEATURES]

    def raw_feature_dict(self) -> Dict[str, float]:
        """Raw model features as a name->value mapping (for explanations)."""
        return {name: float(getattr(self, name)) for name in MODEL_FEATURES}

    def to_dict(self) -> Dict[str, Any]:
        """Full serializable view including metadata and graph placeholder."""
        data = asdict(self)
        return data


class FeatureExtractor:
    """Deterministically derives :class:`WalletFeatures` from transactions.

    The extractor is pure and side-effect free. All time windows and the
    minimum-history threshold come from configuration (overridable per call
    for testing).
    """

    def __init__(
        self,
        burst_window_seconds: Optional[int] = None,
        rapid_passthrough_window_seconds: Optional[int] = None,
        min_transactions: Optional[int] = None,
    ) -> None:
        self.burst_window_seconds = int(
            burst_window_seconds
            if burst_window_seconds is not None
            else settings.ML_BURST_WINDOW_SECONDS
        )
        self.rapid_passthrough_window_seconds = int(
            rapid_passthrough_window_seconds
            if rapid_passthrough_window_seconds is not None
            else settings.ML_RAPID_PASSTHROUGH_WINDOW_SECONDS
        )
        self.min_transactions = int(
            min_transactions
            if min_transactions is not None
            else settings.ML_MIN_TRANSACTIONS
        )

    # -- public API ---------------------------------------------------------

    def extract(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        graph_features: Optional[GraphFeatures] = None,
    ) -> WalletFeatures:
        """Compute behavioral features for ``wallet_address``.

        Args:
            wallet_address: The wallet under analysis.
            chain: Blockchain name (used only for normalization context).
            transactions: Raw transaction history. ``None``/empty yields a
                safe all-defaults record (no ``NaN``/``inf``).
            graph_features: Optional pre-computed graph features. Not derived
                here; simply attached for downstream consumers.
        """
        txs = list(transactions or [])
        wallet = normalize_address(wallet_address, chain)

        wf = WalletFeatures(wallet_address=wallet_address, chain=chain)
        wf.graph = graph_features

        n = len(txs)
        wf.transaction_count = n
        if n == 0:
            # Empty history: everything stays at documented safe defaults.
            wf.incomplete_features = list(MODEL_FEATURES)
            wf.data_completeness = 0.0
            wf.sufficient_history = False
            return wf

        # --- values ---------------------------------------------------------
        values = np.array(
            [self._safe_float(tx.value) for tx in txs], dtype=float
        )
        wf.total_volume = float(values.sum())
        wf.avg_tx_value = float(values.mean())
        wf.median_tx_value = float(np.median(values))
        # Population std (ddof=0). For a single transaction this is 0.0, never
        # NaN, satisfying the "1 tx => std 0" convention.
        wf.std_tx_value = float(values.std(ddof=0)) if n >= 2 else 0.0
        wf.max_tx_value = float(values.max())

        # --- timestamps -----------------------------------------------------
        timestamps = sorted(
            tx.timestamp for tx in txs if isinstance(tx.timestamp, datetime)
        )
        n_ts = len(timestamps)

        # active_days: distinct calendar days on which the wallet transacted.
        # 1 transaction with a valid timestamp => 1. No valid timestamps => 0.
        wf.active_days = len({ts.date() for ts in timestamps})

        # wallet_age_days: span between earliest and latest timestamp.
        # Needs >= 2 timestamps; otherwise 0.0 (documented convention).
        if n_ts >= 2:
            span_seconds = (timestamps[-1] - timestamps[0]).total_seconds()
            wf.wallet_age_days = max(0.0, span_seconds / 86400.0)
        else:
            wf.wallet_age_days = 0.0

        # avg_time_between_tx: mean gap (seconds) between chronologically
        # ordered transactions. Needs >= 2 timestamps; else 0.0.
        if n_ts >= 2:
            diffs = np.diff([ts.timestamp() for ts in timestamps])
            wf.avg_time_between_tx = float(np.mean(diffs)) if diffs.size else 0.0
        else:
            wf.avg_time_between_tx = 0.0

        # tx_velocity_per_hour: transactions per observed active hour.
        # Zero-duration histories (all same instant, or < 2 timestamps) cannot
        # yield a meaningful rate, so we return 0.0 and rely on
        # burst_frequency to capture same-instant clustering. This avoids any
        # division by zero / infinity.
        if n_ts >= 2:
            duration_hours = (
                timestamps[-1] - timestamps[0]
            ).total_seconds() / 3600.0
            wf.tx_velocity_per_hour = (
                float(n_ts / duration_hours) if duration_hours > 0 else 0.0
            )
        else:
            wf.tx_velocity_per_hour = 0.0

        # burst_frequency: fraction of transactions that have at least one
        # neighbouring transaction within ``burst_window_seconds``. Range
        # [0, 1]. Needs >= 2 timestamps; else 0.0.
        wf.burst_frequency = self._burst_frequency(timestamps)

        # --- direction / flow ----------------------------------------------
        in_values: List[float] = []
        out_values: List[float] = []
        counterparties = set()
        for tx in txs:
            frm = normalize_address(tx.from_address, chain)
            to = normalize_address(tx.to_address, chain)
            v = self._safe_float(tx.value)
            is_in = to == wallet
            is_out = frm == wallet
            if is_in:
                in_values.append(v)
                if self._is_real_counterparty(frm, wallet):
                    counterparties.add(frm)
            if is_out:
                out_values.append(v)
                if self._is_real_counterparty(to, wallet):
                    counterparties.add(to)

        in_volume = float(sum(in_values))
        out_volume = float(sum(out_values))

        # in_out_ratio: expressed as the *inflow share* in [0, 1] to keep it
        # bounded and division-safe:
        #     in_volume / (in_volume + out_volume)
        #   ~1.0 -> almost all value flows IN  (accumulation)
        #    0.5 -> balanced, or no flow observed (neutral default)
        #   ~0.0 -> almost all value flows OUT (distribution)
        total_flow = in_volume + out_volume
        wf.in_out_ratio = (in_volume / total_flow) if total_flow > 0 else 0.5

        # largest_inflow_ratio: biggest single inflow / total inflow.
        wf.largest_inflow_ratio = (
            (max(in_values) / in_volume) if in_volume > 0 else 0.0
        )
        # largest_outflow_ratio: biggest single outflow / total outflow.
        # COMPUTED for reporting only — NOT a MODEL_FEATURES entry (Phase 3).
        wf.largest_outflow_ratio = (
            (max(out_values) / out_volume) if out_volume > 0 else 0.0
        )

        # repeated_amount_ratio: share of transactions whose (quantized) value
        # coincides with a value seen 2+ times. Amounts are rounded to 8
        # decimals to absorb float noise. Range [0, 1].
        wf.repeated_amount_ratio = self._repeated_amount_ratio(values)

        # rapid_pass_through_ratio: estimated share of incoming value that
        # leaves again within ``rapid_passthrough_window_seconds``. Uses a
        # greedy, no-double-count matcher over the raw history. Range [0, 1].
        wf.rapid_pass_through_ratio = self._rapid_pass_through_ratio(
            txs, wallet, chain, in_volume
        )

        # unique_counterparties: distinct direct counterparties (the "other"
        # side of each transaction), excluding the wallet itself. This is a
        # direct-neighbour count, NOT a graph traversal.
        wf.unique_counterparties = len(counterparties)

        # --- data-quality metadata -----------------------------------------
        wf.sufficient_history = n >= self.min_transactions
        wf.incomplete_features = self._incomplete_features(
            n_ts=n_ts, in_volume=in_volume, out_volume=out_volume
        )
        wf.data_completeness = self._data_completeness(
            n=n, n_ts=n_ts, in_volume=in_volume, out_volume=out_volume
        )

        return wf

    # -- feature helpers ----------------------------------------------------

    @staticmethod
    def _safe_float(value: Any) -> float:
        """Coerce a transaction value to a finite float (defaults to 0.0)."""
        try:
            f = float(value)
        except (TypeError, ValueError):
            return 0.0
        if not np.isfinite(f):
            return 0.0
        return f

    @staticmethod
    def _is_real_counterparty(normalized_addr: str, wallet: str) -> bool:
        """True if ``normalized_addr`` is a genuine, distinct counterparty.

        Excludes empty strings, the wallet's own address, and API "unknown"
        sentinels (see ``_NON_COUNTERPARTY_SENTINELS``). This prevents
        ``unique_counterparties`` from either double-counting the wallet or
        collapsing many unresolved counterparties into one fake address.
        """
        if not normalized_addr:
            return False
        if normalized_addr == wallet:
            return False
        if normalized_addr in _NON_COUNTERPARTY_SENTINELS:
            return False
        return True

    def _burst_frequency(self, timestamps: List[datetime]) -> float:
        """Fraction of transactions with a neighbour inside the burst window."""
        n_ts = len(timestamps)
        if n_ts < 2:
            return 0.0
        epochs = [ts.timestamp() for ts in timestamps]  # already sorted
        window = float(self.burst_window_seconds)
        bursty = 0
        for i in range(n_ts):
            prev_close = i > 0 and (epochs[i] - epochs[i - 1]) <= window
            next_close = i < n_ts - 1 and (epochs[i + 1] - epochs[i]) <= window
            if prev_close or next_close:
                bursty += 1
        return bursty / n_ts

    @staticmethod
    def _repeated_amount_ratio(values: np.ndarray) -> float:
        """Share of transactions whose quantized value repeats (>= 2 times)."""
        n = values.size
        if n == 0:
            return 0.0
        rounded = np.round(values, 8)
        uniques, counts = np.unique(rounded, return_counts=True)
        repeated_values = set(uniques[counts >= 2].tolist())
        if not repeated_values:
            return 0.0
        repeated = int(sum(1 for v in rounded.tolist() if v in repeated_values))
        return repeated / n

    def _rapid_pass_through_ratio(
        self,
        txs: List[Transaction],
        wallet: str,
        chain: str,
        in_volume: float,
    ) -> float:
        """Estimate inflow value that is forwarded within the configured window.

        Greedy matcher (deterministic, no double counting):
          1. Collect timestamped inflows and outflows (chronological).
          2. Each outflow provides "capacity" that can absorb earlier inflows.
          3. For each inflow, consume outflow capacity occurring in
             ``[t_in, t_in + window]`` up to the inflow amount.
          4. ratio = matched_value / total_inflow_value.

        Only transactions carrying a valid timestamp participate. Returns 0.0
        when there is no timestamped inflow.
        """
        window = float(self.rapid_passthrough_window_seconds)

        inflows: List[tuple] = []   # (epoch, value)
        outflows: List[list] = []   # [epoch, remaining_capacity]
        for tx in txs:
            if not isinstance(tx.timestamp, datetime):
                continue
            frm = normalize_address(tx.from_address, chain)
            to = normalize_address(tx.to_address, chain)
            v = self._safe_float(tx.value)
            epoch = tx.timestamp.timestamp()
            if to == wallet:
                inflows.append((epoch, v))
            if frm == wallet:
                outflows.append([epoch, v])

        timestamped_in_volume = float(sum(v for _, v in inflows))
        if timestamped_in_volume <= 0 or not outflows:
            return 0.0

        inflows.sort(key=lambda x: x[0])
        outflows.sort(key=lambda x: x[0])

        matched = 0.0
        for t_in, v_in in inflows:
            remaining = v_in
            if remaining <= 0:
                continue
            for out in outflows:
                if out[1] <= 0:
                    continue
                t_out = out[0]
                if t_out < t_in:
                    continue
                if t_out > t_in + window:
                    break  # outflows are sorted; no later one fits either
                take = min(remaining, out[1])
                matched += take
                out[1] -= take
                remaining -= take
                if remaining <= 0:
                    break

        ratio = matched / timestamped_in_volume
        # Guard against float drift so the result stays within [0, 1].
        return float(min(1.0, max(0.0, ratio)))

    # -- data-quality helpers ----------------------------------------------

    @staticmethod
    def _incomplete_features(
        n_ts: int, in_volume: float, out_volume: float
    ) -> List[str]:
        """List MODEL features that fell back to defaults for lack of data.

        Only names present in ``MODEL_FEATURES`` are reported. Note
        ``largest_outflow_ratio`` is intentionally excluded here because it is
        no longer an ML feature (Phase 3), even though it is still computed.
        """
        missing: List[str] = []
        if n_ts < 2:
            missing.extend(
                [
                    "wallet_age_days",
                    "avg_time_between_tx",
                    "tx_velocity_per_hour",
                    "burst_frequency",
                ]
            )
        if in_volume <= 0:
            missing.extend(["largest_inflow_ratio", "rapid_pass_through_ratio"])
        if in_volume <= 0 and out_volume <= 0:
            missing.append("in_out_ratio")
        # Preserve order, drop duplicates.
        seen = set()
        ordered = []
        for name in missing:
            if name not in seen:
                seen.add(name)
                ordered.append(name)
        return ordered

    def _data_completeness(
        self, n: int, n_ts: int, in_volume: float, out_volume: float
    ) -> float:
        """Heuristic 0..1 score describing how much evidence is available.

        Mean of three sub-scores:
          * count:      min(n / min_transactions, 1.0)
          * timestamps: fraction of transactions carrying a valid timestamp
          * direction:  1.0 if both inflow and outflow observed, 0.5 if only
                        one side, 0.0 if neither
        """
        count_component = min(n / max(self.min_transactions, 1), 1.0)
        timestamp_component = (n_ts / n) if n > 0 else 0.0
        if in_volume > 0 and out_volume > 0:
            direction_component = 1.0
        elif in_volume > 0 or out_volume > 0:
            direction_component = 0.5
        else:
            direction_component = 0.0
        completeness = (
            count_component + timestamp_component + direction_component
        ) / 3.0
        return float(min(1.0, max(0.0, completeness)))
