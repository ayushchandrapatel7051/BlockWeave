#!/usr/bin/env python
"""
DEVELOPMENT-ONLY behavioral-feature inspection tool.

Purpose
-------
Before we train the final behavioral Isolation Forest, we need to understand
how the ``MODEL_FEATURES`` actually behave on the project's real data. This
script samples wallets, extracts the RAW features via the existing
``FeatureExtractor`` (no definition changes, no preprocessing changes), and
prints a distribution + data-quality report.

Important architectural note (verified against the repo)
--------------------------------------------------------
There is NO persisted ``transactions`` table in PostgreSQL. The database holds
users / cases / analyses / vasp_clusters / sanctioned_addresses only.
Transactions are fetched live from the blockchain APIs
(``BlockchainFactory.create(chain).get_transactions(...)``) — that is the
repository's actual transaction-retrieval convention, and this tool reuses it.
The persisted list of *real wallets the system has looked at* lives in the
``analyses.wallet_address`` column, so that is the default wallet source.

Wallet sources (``--source``)
------------------------------
* ``analyses``  (default) : distinct (wallet_address, chain) from the analyses
                            table. Transactions fetched live via the API layer.
* ``file``                : a text/CSV file, one ``address[,chain]`` per line.
                            Transactions fetched live via the API layer.
* ``self-test``           : SYNTHETIC wallets (``src.risk.synthetic_data``) used
                            ONLY to validate this tool's mechanics offline.
                            Clearly labelled; never a real-data finding.

This tool is READ-ONLY and does not modify the risk pipeline, feature
definitions, model preprocessing, or the database. It never labels wallets.

Usage (from backend/, venv active)
----------------------------------
    python -m scripts.inspect_risk_features                     # analyses table
    python -m scripts.inspect_risk_features --min-transactions 5
    python -m scripts.inspect_risk_features --source file --addresses-file wallets.txt --chain ethereum
    python -m scripts.inspect_risk_features --source self-test  # offline mechanics check
    python -m scripts.inspect_risk_features --csv feature_inspection.csv

Phase-2 multi-wallet validation
-------------------------------
The analyses table may hold only a handful of real wallets. To validate the
features across ~20-50 distinct REAL wallets, ``--expand-counterparties`` tops
up the sample with real 1-hop counterparties discovered from the seed wallets'
own transaction history (same existing provider; still real on-chain data).
This is a sampling aid only — it never labels wallets.

    python -m scripts.inspect_risk_features --wallets 30 --expand-counterparties \
        --report-md docs/risk_feature_validation.md --csv feature_inspection.csv
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import logging
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

# Silence SQLAlchemy echo (ENV=development turns it on) so the report is readable.
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

from src.blockchain.base import Transaction  # noqa: E402
from src.risk.features import (  # noqa: E402
    MODEL_FEATURES,
    FeatureExtractor,
    normalize_address,
)
from src.utils.config import settings  # noqa: E402

# Non-address sentinels emitted by the blockchain layer when it cannot resolve
# an address (bitcoin.py / tron.py). Used for data-quality reporting only.
_UNKNOWN_SENTINELS = {"unknown", ""}

# Heuristic thresholds for the derived flags (inspection only — nothing is
# removed or modified automatically).
NEAR_CONSTANT_CV = 0.01          # coefficient of variation below this => near-constant
NEAR_CONSTANT_DOMINANCE = 0.99   # single value covers >= this fraction => near-constant
HIGH_SKEW_ABS = 2.0              # |skewness| above this => highly skewed
HIGH_OUTLIER_RATIO = 0.10        # Tukey-outlier fraction above this => outlier-dominated
HIGH_CORR_ABS = 0.85             # |correlation| above this => flag the pair

# Thresholds used only for the (non-binding) per-feature recommendations.
REDUNDANT_CORR_ABS = 0.97        # near-duplicate feature pair
ZERO_SENSITIVITY = 0.20          # >=20% aggregate change when zeros excluded
MIN_RELIABLE_WALLETS = 10        # below this, recommendations are "provisional"

# Monetary features whose value is directly derived from tx `value`. These are
# the ones the zero-value investigation recomputes with zeros excluded.
MONETARY_FEATURES = [
    "total_volume",
    "avg_tx_value",
    "median_tx_value",
    "std_tx_value",
    "max_tx_value",
]


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------
@dataclass
class WalletRecord:
    address: str
    chain: str
    transactions: List[Transaction] = field(default_factory=list)
    fetch_error: Optional[str] = None


# ---------------------------------------------------------------------------
# Wallet sourcing
# ---------------------------------------------------------------------------
def load_wallets_from_analyses(chain: Optional[str], limit: int) -> List[Tuple[str, str]]:
    """Distinct (wallet_address, chain) from the analyses table."""
    from src.database.session import SessionLocal
    from src.models import Analysis

    # Importing the session creates the engine with echo=True in dev, which
    # re-enables SQL logging; silence it so the report stays readable.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    db = SessionLocal()
    try:
        q = db.query(Analysis.wallet_address, Analysis.chain).distinct()
        if chain:
            q = q.filter(Analysis.chain == chain)
        rows = q.limit(limit).all()
        return [(addr, ch) for addr, ch in rows if addr and ch]
    finally:
        db.close()


def load_wallets_from_file(path: str, default_chain: Optional[str]) -> List[Tuple[str, str]]:
    """Load ``address[,chain]`` lines. Blank lines and ``#`` comments ignored."""
    wallets: List[Tuple[str, str]] = []
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"addresses file not found: {path}")
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.replace("\t", ",").split(",") if x.strip()]
        if not parts:
            continue
        addr = parts[0]
        ch = parts[1] if len(parts) > 1 else default_chain
        if not ch:
            raise ValueError(
                f"no chain for address {addr!r}; pass --chain or add a chain column"
            )
        wallets.append((addr, ch))
    return wallets


# ---------------------------------------------------------------------------
# Transaction fetching (reuses the existing blockchain API layer)
# ---------------------------------------------------------------------------
async def _fetch_one(
    address: str,
    chain: str,
    tx_limit: int,
    sem: asyncio.Semaphore,
    delay: float = 0.0,
) -> WalletRecord:
    from src.blockchain import BlockchainFactory

    async with sem:
        try:
            api = BlockchainFactory.create(chain)
            txs = await api.get_transactions(address, limit=tx_limit)
            if delay > 0:
                await asyncio.sleep(delay)  # politeness for rate-limited APIs
            return WalletRecord(address=address, chain=chain, transactions=txs)
        except Exception as exc:  # network / invalid / rate-limit
            return WalletRecord(
                address=address, chain=chain, fetch_error=f"{type(exc).__name__}: {exc}"
            )


async def fetch_wallets(
    wallets: List[Tuple[str, str]],
    tx_limit: int,
    concurrency: int,
    delay: float = 0.0,
) -> List[WalletRecord]:
    sem = asyncio.Semaphore(max(1, concurrency))
    tasks = [_fetch_one(addr, ch, tx_limit, sem, delay) for addr, ch in wallets]
    return await asyncio.gather(*tasks)


def discover_counterparties(
    records: List[WalletRecord],
    exclude_norm: set,
) -> List[Tuple[str, str]]:
    """Extract distinct 1-hop counterparties from already-fetched transactions.

    Reuses only data the existing provider already returned (no new API). Real
    on-chain addresses that transacted with the seed wallets, used to enlarge
    the real sample when the analyses table is too small. Sentinels
    ("unknown"/"contract_creation"/empty) and already-known wallets are
    excluded. Ordering is deterministic: most-frequent first, then address.
    """
    freq: Counter = Counter()
    representative: Dict[str, str] = {}
    chain_of: Dict[str, str] = {}
    skip = {"unknown", "", "contract_creation"} | set(exclude_norm)

    for rec in records:
        if rec.fetch_error is not None:
            continue
        seed_norm = normalize_address(rec.address, rec.chain)
        for tx in rec.transactions:
            for raw in (tx.from_address, tx.to_address):
                norm = normalize_address(raw, rec.chain)
                if not norm or norm in skip or norm == seed_norm:
                    continue
                freq[norm] += 1
                representative.setdefault(norm, raw)
                chain_of.setdefault(norm, rec.chain)

    ordered = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(representative[n], chain_of[n]) for n, _ in ordered]


def build_self_test_records(n_normal: int, n_anomalous: int, seed: int) -> List[WalletRecord]:
    """SYNTHETIC records for offline validation of this tool. NOT real data."""
    from src.risk.synthetic_data import generate_dataset

    records: List[WalletRecord] = []
    for wallet, _kind, txs in generate_dataset(n_normal, n_anomalous, seed=seed):
        records.append(WalletRecord(address=wallet, chain="ethereum", transactions=txs))
    return records


def _parse_amount(raw: str) -> float:
    """Parse an Etherscan 'Amount' cell like '0.00843862 ETH' / '0 ETH' -> float."""
    if raw is None:
        return 0.0
    s = str(raw).strip().strip('"')
    if not s:
        return 0.0
    # Drop a trailing currency symbol/ticker if present.
    token = s.split()[0].replace(",", "")
    try:
        v = float(token)
    except ValueError:
        return 0.0
    return v if np.isfinite(v) else 0.0


def load_records_from_tx_csv(path: str, chain: str = "ethereum") -> List[WalletRecord]:
    """Ingest an Etherscan-style transaction export and group it by wallet.

    Expected header columns (case/space tolerant): Transaction Hash, Status,
    Blockno, DateTime (UTC), From, To, Amount, Txn Fee. Each distinct address
    that appears as a From or To becomes a candidate wallet whose transaction
    list is every row it participates in — mirroring how a wallet's real
    history contains both its inflows and outflows.

    NOTE: This reuses the existing ``Transaction`` representation and the
    existing FeatureExtractor. No new blockchain API is added; the CSV simply
    supplies transactions directly.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"transaction CSV not found: {path}")

    from datetime import datetime as _dt

    def _norm_key(name: str) -> str:
        return name.strip().lower().replace("_", " ")

    rows_by_wallet: Dict[str, List[Transaction]] = {}
    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        # Map flexible header names -> canonical keys.
        field_map = {_norm_key(k): k for k in (reader.fieldnames or [])}

        def col(row, *candidates, default=""):
            for c in candidates:
                key = field_map.get(_norm_key(c))
                if key is not None and row.get(key) not in (None, ""):
                    return row.get(key)
            return default

        for row in reader:
            frm = str(col(row, "From", "from")).strip().strip('"')
            to = str(col(row, "To", "to")).strip().strip('"')
            if not frm and not to:
                continue
            tx_hash = str(col(row, "Transaction Hash", "Txhash", "hash")).strip().strip('"')
            status_raw = str(col(row, "Status", default="")).strip().strip('"').lower()
            status = "success" if (status_raw == "" or status_raw.startswith("success")) else "failed"
            value = _parse_amount(col(row, "Amount", "Value", "Value_IN(ETH)"))
            fee = _parse_amount(col(row, "Txn Fee", "TxnFee", "Fee"))
            block_raw = str(col(row, "Blockno", "Block", default="0")).strip().strip('"')
            try:
                block_number = int(block_raw)
            except ValueError:
                block_number = 0
            dt_raw = str(col(row, "DateTime (UTC)", "DateTime", "UnixTimestamp", default="")).strip().strip('"')
            timestamp = None
            if dt_raw:
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M:%S"):
                    try:
                        timestamp = _dt.strptime(dt_raw, fmt)
                        break
                    except ValueError:
                        continue
                if timestamp is None:
                    # maybe a unix timestamp
                    try:
                        timestamp = _dt.utcfromtimestamp(int(dt_raw))
                    except (ValueError, OSError):
                        timestamp = None

            tx = Transaction(
                tx_hash=tx_hash or "unknown",
                from_address=frm or "unknown",
                to_address=to or "unknown",
                value=value,
                timestamp=timestamp,
                block_number=block_number,
                fee=fee,
                confirmations=0,
                status=status,
            )
            for participant in (frm, to):
                if participant:
                    rows_by_wallet.setdefault(participant, []).append(tx)

    # Deterministic order: most-active wallets first, then address.
    ordered = sorted(rows_by_wallet.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    return [WalletRecord(address=addr, chain=chain, transactions=txs) for addr, txs in ordered]


# ---------------------------------------------------------------------------
# Statistics helpers
# ---------------------------------------------------------------------------
def _skewness(x: np.ndarray) -> float:
    """Fisher-Pearson skewness; 0.0 for <3 points or zero variance."""
    x = np.asarray(x, dtype=float)
    n = x.size
    if n < 3:
        return 0.0
    m = x.mean()
    s = x.std(ddof=0)
    if s == 0:
        return 0.0
    return float((((x - m) / s) ** 3).mean())


def _outlier_ratio(x: np.ndarray) -> float:
    """Tukey (1.5*IQR) outlier fraction. If IQR==0, fraction != median."""
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return 0.0
    q1, q3 = np.percentile(x, [25, 75])
    iqr = q3 - q1
    if iqr <= 0:
        med = float(np.median(x))
        return float(np.mean(~np.isclose(x, med)))
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return float(np.mean((x < lo) | (x > hi)))


def _dominant_fraction(x: np.ndarray) -> float:
    """Fraction covered by the single most common (rounded) value."""
    if x.size == 0:
        return 1.0
    rounded = np.round(x, 12)
    _vals, counts = np.unique(rounded, return_counts=True)
    return float(counts.max() / x.size)


@dataclass
class FeatureStat:
    name: str
    n: int
    unavailable: int
    zeros: int
    minimum: float
    maximum: float
    mean: float
    median: float
    std: float
    p25: float
    p75: float
    p90: float
    p95: float
    p99: float
    skew: float
    outlier_ratio: float
    dominant_fraction: float

    @property
    def is_constant(self) -> bool:
        return self.maximum == self.minimum

    @property
    def is_near_constant(self) -> bool:
        if self.is_constant:
            return True
        cv = self.std / (abs(self.mean) + 1e-12)
        return cv < NEAR_CONSTANT_CV or self.dominant_fraction >= NEAR_CONSTANT_DOMINANCE

    @property
    def is_highly_skewed(self) -> bool:
        return abs(self.skew) >= HIGH_SKEW_ABS

    @property
    def is_outlier_dominated(self) -> bool:
        return self.outlier_ratio >= HIGH_OUTLIER_RATIO


def compute_feature_stats(
    feature_rows: List[Dict[str, float]],
    unavailable_counts: Dict[str, int],
) -> List[FeatureStat]:
    stats: List[FeatureStat] = []
    for name in MODEL_FEATURES:
        col = np.array([row[name] for row in feature_rows], dtype=float)
        if col.size == 0:
            stats.append(FeatureStat(name, 0, unavailable_counts.get(name, 0),
                                     0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1.0))
            continue
        p25, p75, p90, p95, p99 = np.percentile(col, [25, 75, 90, 95, 99])
        stats.append(
            FeatureStat(
                name=name,
                n=col.size,
                unavailable=unavailable_counts.get(name, 0),
                zeros=int(np.sum(col == 0.0)),
                minimum=float(col.min()),
                maximum=float(col.max()),
                mean=float(col.mean()),
                median=float(np.median(col)),
                std=float(col.std(ddof=0)),
                p25=float(p25),
                p75=float(p75),
                p90=float(p90),
                p95=float(p95),
                p99=float(p99),
                skew=_skewness(col),
                outlier_ratio=_outlier_ratio(col),
                dominant_fraction=_dominant_fraction(col),
            )
        )
    return stats


def top_correlations(
    feature_rows: List[Dict[str, float]],
    threshold: float = HIGH_CORR_ABS,
) -> Tuple[List[Tuple[str, str, float]], Optional[np.ndarray]]:
    """Return (flagged high-|corr| pairs, full matrix). Constant cols skipped."""
    if len(feature_rows) < 3:
        return [], None
    matrix = np.array([[row[n] for n in MODEL_FEATURES] for row in feature_rows], dtype=float)
    stds = matrix.std(axis=0, ddof=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(matrix, rowvar=False)
    pairs: List[Tuple[str, str, float]] = []
    for i in range(len(MODEL_FEATURES)):
        for j in range(i + 1, len(MODEL_FEATURES)):
            if stds[i] == 0 or stds[j] == 0:
                continue
            c = corr[i, j]
            if np.isfinite(c) and abs(c) >= threshold:
                pairs.append((MODEL_FEATURES[i], MODEL_FEATURES[j], float(c)))
    pairs.sort(key=lambda t: abs(t[2]), reverse=True)
    return pairs, corr


# ---------------------------------------------------------------------------
# Data-quality checks (over raw transactions)
# ---------------------------------------------------------------------------
@dataclass
class DataQuality:
    total_tx: int = 0
    unknown_addr_tx: int = 0
    missing_timestamp_tx: int = 0
    zero_value_tx: int = 0
    duplicate_hash_tx: int = 0
    wallets_with_duplicate_hash: int = 0
    negative_value_tx: int = 0
    large_value_tx: int = 0          # > global p99
    global_value_p99: float = 0.0
    global_value_max: float = 0.0
    tx_count_distribution: Counter = field(default_factory=Counter)


def compute_data_quality(records: List[WalletRecord]) -> DataQuality:
    dq = DataQuality()
    all_values: List[float] = []
    for rec in records:
        if rec.fetch_error is not None:
            continue
        txs = rec.transactions
        dq.tx_count_distribution[len(txs)] += 1
        seen_hashes = Counter(tx.tx_hash for tx in txs if tx.tx_hash)
        dupes_here = sum(c - 1 for c in seen_hashes.values() if c > 1)
        if dupes_here > 0:
            dq.wallets_with_duplicate_hash += 1
            dq.duplicate_hash_tx += dupes_here
        for tx in txs:
            dq.total_tx += 1
            frm = normalize_address(tx.from_address, rec.chain)
            to = normalize_address(tx.to_address, rec.chain)
            if frm in _UNKNOWN_SENTINELS or to in _UNKNOWN_SENTINELS:
                dq.unknown_addr_tx += 1
            if tx.timestamp is None:
                dq.missing_timestamp_tx += 1
            v = tx.value
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = 0.0
            if not np.isfinite(v):
                v = 0.0
            if v == 0.0:
                dq.zero_value_tx += 1
            if v < 0.0:
                dq.negative_value_tx += 1
            all_values.append(v)

    if all_values:
        arr = np.array(all_values, dtype=float)
        dq.global_value_p99 = float(np.percentile(arr, 99))
        dq.global_value_max = float(arr.max())
        dq.large_value_tx = int(np.sum(arr > dq.global_value_p99))
    return dq


# ---------------------------------------------------------------------------
# Zero-value transaction investigation (investigation only; no calc changes)
# ---------------------------------------------------------------------------
@dataclass
class ZeroValueInvestigation:
    total_tx: int = 0
    zero_tx: int = 0
    nonzero_tx: int = 0
    zero_with_fee: int = 0          # gas paid => real contract interaction
    zero_without_fee: int = 0
    zero_failed: int = 0           # status == "failed"
    zero_contract_creation: int = 0
    wallets_compared: int = 0
    monetary_full: Dict[str, float] = field(default_factory=dict)
    monetary_nonzero: Dict[str, float] = field(default_factory=dict)
    monetary_rel_change: Dict[str, float] = field(default_factory=dict)

    @property
    def zero_pct(self) -> float:
        return 100.0 * self.zero_tx / self.total_tx if self.total_tx else 0.0

    @property
    def nonzero_pct(self) -> float:
        return 100.0 * self.nonzero_tx / self.total_tx if self.total_tx else 0.0


def _safe_value(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if np.isfinite(f) else 0.0


def investigate_zero_value(
    records: List[WalletRecord],
    extractor: FeatureExtractor,
    min_tx: int,
) -> ZeroValueInvestigation:
    """Quantify zero-value transactions and their effect on monetary features.

    Uses ONLY fields already returned by the provider (value, fee, status,
    to_address). It does NOT modify any feature definition: to estimate the
    impact of excluding zero-value txs, it simply re-runs the *existing*
    FeatureExtractor on a filtered copy (value > 0) and compares aggregates.
    """
    inv = ZeroValueInvestigation()
    full_rows: List[Dict[str, float]] = []
    nz_rows: List[Dict[str, float]] = []

    for rec in records:
        if rec.fetch_error is not None:
            continue
        txs = rec.transactions
        for tx in txs:
            inv.total_tx += 1
            v = _safe_value(tx.value)
            if v == 0.0:
                inv.zero_tx += 1
                if _safe_value(tx.fee) > 0:
                    inv.zero_with_fee += 1
                else:
                    inv.zero_without_fee += 1
                if getattr(tx, "status", None) == "failed":
                    inv.zero_failed += 1
                if normalize_address(tx.to_address, rec.chain) == "contract_creation":
                    inv.zero_contract_creation += 1
            else:
                inv.nonzero_tx += 1

        # Per-wallet monetary comparison (only wallets that still qualify).
        nz_txs = [t for t in txs if _safe_value(t.value) > 0]
        if len(txs) >= min_tx:
            wf_full = extractor.extract(rec.address, rec.chain, txs)
            wf_nz = extractor.extract(rec.address, rec.chain, nz_txs)
            full_rows.append(wf_full.raw_feature_dict())
            nz_rows.append(wf_nz.raw_feature_dict())

    inv.wallets_compared = len(full_rows)
    if full_rows:
        for name in MONETARY_FEATURES:
            full_mean = float(np.mean([r[name] for r in full_rows]))
            nz_mean = float(np.mean([r[name] for r in nz_rows]))
            inv.monetary_full[name] = full_mean
            inv.monetary_nonzero[name] = nz_mean
            inv.monetary_rel_change[name] = (
                (nz_mean - full_mean) / (abs(full_mean) + 1e-12)
            )
    return inv


# ---------------------------------------------------------------------------
# Non-binding per-feature recommendations (KEEP / KEEP WITH CAUTION / REWORK)
# ---------------------------------------------------------------------------
def recommend_features(
    stats: List[FeatureStat],
    corr_pairs: List[Tuple[str, str, float]],
    zero_inv: ZeroValueInvestigation,
    n_wallets: int,
) -> Dict[str, Tuple[str, str]]:
    """Return {feature: (verdict, reason)}. Nothing is changed automatically.

    Verdict rules (heuristic, inspection-only):
      * REMOVE/REWORK : constant across a reliable sample (no signal), OR
                        unavailable for a majority of wallets.
      * KEEP WITH CAUTION : near-constant, near-duplicate of another feature,
                        highly skewed, outlier-dominated, zero-dominated, or
                        materially zero-value-sensitive (monetary features).
      * KEEP : none of the above triggered in this sample.
    Model-side note: skew on the heavy-tailed features is already dampened by
    the log1p transform in ml_scoring; it is surfaced here for awareness.
    """
    # map feature -> set of near-duplicate partners
    redundant: Dict[str, List[str]] = {n: [] for n in MODEL_FEATURES}
    for a, b, c in corr_pairs:
        if abs(c) >= REDUNDANT_CORR_ABS:
            redundant[a].append(f"{b} (r={c:+.2f})")
            redundant[b].append(f"{a} (r={c:+.2f})")

    provisional = n_wallets < MIN_RELIABLE_WALLETS
    out: Dict[str, Tuple[str, str]] = {}
    for s in stats:
        reasons: List[str] = []
        verdict = "KEEP"
        unavail_frac = (s.unavailable / s.n) if s.n else 0.0
        zero_frac = (s.zeros / s.n) if s.n else 0.0

        # -- strongest verdict: REMOVE/REWORK --
        if s.is_constant and n_wallets >= MIN_RELIABLE_WALLETS:
            verdict = "REMOVE/REWORK"
            reasons.append("constant across sampled wallets (no variance => no signal)")
        elif unavail_frac >= 0.5:
            verdict = "REMOVE/REWORK"
            reasons.append(
                f"unavailable for {unavail_frac*100:.0f}% of wallets "
                "(direction/timestamp data absent) - rework or gate on availability"
            )
        elif s.is_constant:
            verdict = "KEEP WITH CAUTION"
            reasons.append("constant in this sample, but sample too small to trust")

        # -- KEEP WITH CAUTION accumulators --
        if verdict != "REMOVE/REWORK":
            if s.is_near_constant:
                verdict = "KEEP WITH CAUTION"
                reasons.append("near-constant (very low variance / single dominant value)")
            if redundant[s.name]:
                verdict = "KEEP WITH CAUTION"
                reasons.append("near-duplicate of " + ", ".join(sorted(set(redundant[s.name]))))
            if s.is_highly_skewed:
                verdict = "KEEP WITH CAUTION"
                reasons.append(
                    f"highly skewed (skew={s.skew:.1f}; log1p in ml_scoring mitigates this)"
                )
            if s.is_outlier_dominated:
                verdict = "KEEP WITH CAUTION"
                reasons.append(f"outlier-dominated ({s.outlier_ratio*100:.0f}% Tukey outliers)")
            if zero_frac >= 0.5:
                verdict = "KEEP WITH CAUTION"
                reasons.append(f"zero-dominated ({zero_frac*100:.0f}% of wallets are zero)")
            if 0.0 < unavail_frac < 0.5:
                verdict = "KEEP WITH CAUTION"
                reasons.append(f"unavailable for {unavail_frac*100:.0f}% of wallets")
            if s.name in MONETARY_FEATURES:
                rc = zero_inv.monetary_rel_change.get(s.name)
                if rc is not None and abs(rc) >= ZERO_SENSITIVITY:
                    verdict = "KEEP WITH CAUTION"
                    reasons.append(
                        f"sensitive to zero-value txs ({rc*100:+.0f}% aggregate change when excluded)"
                    )

        if not reasons:
            reasons.append("well-behaved distribution; no issues detected in this sample")

        prefix = "(provisional) " if provisional else ""
        out[s.name] = (verdict, prefix + "; ".join(reasons))
    return out


# ---------------------------------------------------------------------------
# Sanctioned matches (report count only — never a feature or label)
# ---------------------------------------------------------------------------
def count_sanction_matches(wallets: List[Tuple[str, str]]) -> Optional[int]:
    try:
        from src.database.session import SessionLocal
        from src.risk.intelligence import SanctionIntelligence
    except Exception:
        return None
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    try:
        db = SessionLocal()
    except Exception:
        return None
    try:
        intel = SanctionIntelligence(db)
        # One batch query per chain (avoids a query per wallet).
        by_chain: Dict[str, List[str]] = {}
        for addr, ch in wallets:
            by_chain.setdefault(ch, []).append(addr)
        matches = 0
        for ch, addrs in by_chain.items():
            matches += len(intel.check_addresses(addrs, ch))
        return matches
    except Exception:
        return None
    finally:
        try:
            db.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def _fmt(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1e6 or (abs(v) < 1e-4 and v != 0):
        return f"{v:.3e}"
    return f"{v:.4f}"


def print_report(
    source: str,
    n_sampled: int,
    n_fetch_errors: int,
    n_small: int,
    min_tx: int,
    stats: List[FeatureStat],
    dq: DataQuality,
    corr_pairs: List[Tuple[str, str, float]],
    sanction_matches: Optional[int],
) -> None:
    line = "=" * 100
    print(line)
    print("BEHAVIORAL FEATURE INSPECTION  (development-only, read-only, no labels)")
    print(line)
    if source == "self-test":
        print("!! SOURCE = self-test : SYNTHETIC DATA. These numbers are NOT a real-data finding. !!")
    print(f"wallet source           : {source}")
    print(f"wallets sampled         : {n_sampled}")
    print(f"fetch errors            : {n_fetch_errors}")
    print(f"excluded (< {min_tx} tx)      : {n_small}")
    n_included = stats[0].n if stats else 0
    print(f"wallets in feature stats: {n_included}")
    if sanction_matches is not None:
        print(f"sanctioned matches      : {sanction_matches}  (reported only; NOT a feature/label)")
    else:
        print("sanctioned matches      : n/a (no DB / lookup unavailable)")

    if n_included == 0:
        print("\nNo wallets qualified for feature statistics. Nothing more to report.")
        print("Populate the analyses table or pass --source file with enough history.")
        return

    # -- data quality --
    print("\n" + "-" * 100)
    print("DATA QUALITY  (over raw fetched transactions)")
    print("-" * 100)
    tt = dq.total_tx or 1

    def pct(x: int) -> str:
        return f"{100.0 * x / tt:5.1f}%"

    print(f"total transactions            : {dq.total_tx}")
    print(f"'unknown'/empty-address tx    : {dq.unknown_addr_tx} ({pct(dq.unknown_addr_tx)})")
    print(f"missing-timestamp tx          : {dq.missing_timestamp_tx} ({pct(dq.missing_timestamp_tx)})")
    print(f"zero-value tx                 : {dq.zero_value_tx} ({pct(dq.zero_value_tx)})")
    print(f"negative-value tx             : {dq.negative_value_tx} ({pct(dq.negative_value_tx)})")
    print(f"duplicate tx-hash (extra) tx  : {dq.duplicate_hash_tx} "
          f"(in {dq.wallets_with_duplicate_hash} wallet(s))")
    print(f"large-value tx (> global p99) : {dq.large_value_tx}  "
          f"[p99={_fmt(dq.global_value_p99)}, max={_fmt(dq.global_value_max)}]")

    # tx-count distribution summary
    counts = np.array(
        [c for c, n in dq.tx_count_distribution.items() for _ in range(n)], dtype=float
    ) if dq.tx_count_distribution else np.array([])
    if counts.size:
        small_hist = int(np.sum(counts < min_tx))
        print(
            f"tx-count per wallet           : min={int(counts.min())} "
            f"median={int(np.median(counts))} max={int(counts.max())} "
            f"| wallets with < {min_tx} tx: {small_hist}"
        )

    # -- per-feature statistics --
    print("\n" + "-" * 100)
    print("PER-FEATURE STATISTICS (RAW values from FeatureExtractor)")
    print("-" * 100)
    hdr = (
        f"{'feature':<26}{'unavail':>8}{'zeros':>7}{'min':>10}{'median':>11}"
        f"{'mean':>11}{'max':>12}{'std':>11}{'p95':>11}{'p99':>11}{'skew':>9}{'outl%':>8}"
    )
    print(hdr)
    print("-" * len(hdr))
    for s in stats:
        print(
            f"{s.name:<26}{s.unavailable:>8}{s.zeros:>7}{_fmt(s.minimum):>10}"
            f"{_fmt(s.median):>11}{_fmt(s.mean):>11}{_fmt(s.maximum):>12}"
            f"{_fmt(s.std):>11}{_fmt(s.p95):>11}{_fmt(s.p99):>11}"
            f"{s.skew:>9.2f}{100 * s.outlier_ratio:>7.1f}%"
        )
    print("\n(full percentiles: p25/p75/p90 available in --csv export)")

    # -- flags --
    print("\n" + "-" * 100)
    print("FLAGS")
    print("-" * 100)
    const = [s.name for s in stats if s.is_constant]
    near = [s.name for s in stats if s.is_near_constant and not s.is_constant]
    skewed = [s.name for s in stats if s.is_highly_skewed]
    outliers = [s.name for s in stats if s.is_outlier_dominated]
    unavailable = [f"{s.name} ({s.unavailable})" for s in stats if s.unavailable > 0]

    print(f"constant features            : {', '.join(const) if const else 'none'}")
    print(f"near-constant features       : {', '.join(near) if near else 'none'}")
    print(f"highly skewed (|skew|>={HIGH_SKEW_ABS}) : {', '.join(skewed) if skewed else 'none'}")
    print(f"outlier-dominated (>{int(HIGH_OUTLIER_RATIO*100)}%)   : {', '.join(outliers) if outliers else 'none'}")
    print(f"features w/ unavailable data : {', '.join(unavailable) if unavailable else 'none'}")

    # -- correlations --
    print("\n" + "-" * 100)
    print(f"HIGH FEATURE CORRELATIONS (|r| >= {HIGH_CORR_ABS})")
    print("-" * 100)
    if not corr_pairs:
        if n_included < 3:
            print("not enough wallets to compute correlations (need >= 3).")
        else:
            print("none above threshold.")
    else:
        for a, b, c in corr_pairs:
            print(f"  {c:+.3f}   {a}  <->  {b}")
    print(line)


def write_csv(path: str, wallets_features: List[Tuple[str, str, Dict[str, float]]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["wallet_address", "chain"] + list(MODEL_FEATURES))
        for addr, chain, feats in wallets_features:
            writer.writerow([addr, chain] + [feats[n] for n in MODEL_FEATURES])
    print(f"\nCSV written: {p}  ({len(wallets_features)} wallets)  [do NOT commit this file]")


def print_zero_value(inv: ZeroValueInvestigation) -> None:
    print("\n" + "-" * 100)
    print("ZERO-VALUE TRANSACTION INVESTIGATION (native `value` field)")
    print("-" * 100)
    if inv.total_tx == 0:
        print("no transactions to analyze.")
        return
    print(f"transactions with value == 0  : {inv.zero_tx} ({inv.zero_pct:.1f}%)")
    print(f"transactions with value  > 0  : {inv.nonzero_tx} ({inv.nonzero_pct:.1f}%)")
    zt = inv.zero_tx or 1
    print("among the zero-value transactions (inferred from existing fields only):")
    print(f"   paid gas (fee > 0)         : {inv.zero_with_fee} ({100*inv.zero_with_fee/zt:.1f}%)  "
          f"-> active contract/token interaction, not dust")
    print(f"   no fee recorded            : {inv.zero_without_fee} ({100*inv.zero_without_fee/zt:.1f}%)")
    print(f"   status == failed           : {inv.zero_failed} ({100*inv.zero_failed/zt:.1f}%)")
    print(f"   contract-creation target   : {inv.zero_contract_creation}")
    print("   NOTE: the normalized Transaction has no input-data/method-id/token-log")
    print("   fields, so token-vs-contract cannot be classified definitively here.")
    if inv.monetary_rel_change:
        print(f"\nmonetary features: full vs zero-excluded (across {inv.wallets_compared} wallet(s))")
        print(f"   {'feature':<20}{'full mean':>14}{'nonzero mean':>16}{'rel change':>12}")
        for name in MONETARY_FEATURES:
            fm = inv.monetary_full.get(name, 0.0)
            nm = inv.monetary_nonzero.get(name, 0.0)
            rc = inv.monetary_rel_change.get(name, 0.0)
            print(f"   {name:<20}{_fmt(fm):>14}{_fmt(nm):>16}{100*rc:>11.1f}%")


def print_recommendations(recs: Dict[str, Tuple[str, str]]) -> None:
    print("\n" + "-" * 100)
    print("PER-FEATURE RECOMMENDATION (non-binding; nothing changed automatically)")
    print("-" * 100)
    for name in MODEL_FEATURES:
        verdict, reason = recs[name]
        print(f"  {verdict:<18} {name:<26} {reason}")
    print("=" * 100)


def write_markdown_report(
    path: str,
    *,
    source: str,
    expanded: bool,
    n_seed: int,
    n_sampled: int,
    n_fetch_errors: int,
    n_small: int,
    n_included: int,
    min_tx: int,
    tx_limit: int,
    chain_breakdown: Dict[str, int],
    stats: List[FeatureStat],
    dq: DataQuality,
    zero_inv: ZeroValueInvestigation,
    corr_pairs: List[Tuple[str, str, float]],
    recs: Dict[str, Tuple[str, str]],
    sanction_matches: Optional[int],
) -> None:
    from datetime import datetime, timezone

    L: List[str] = []
    L.append("# Risk Feature Validation (Phase 2)")
    L.append("")
    L.append(f"_Generated: {datetime.now(timezone.utc).isoformat()} — "
             "development-only, read-only. No feature definitions or the ML model were changed._")
    L.append("")
    L.append("## Scope & method")
    L.append("")
    L.append("- Wallets are sourced from the existing `analyses` table (real wallets the "
             "system has analyzed). Transactions are fetched through the existing blockchain "
             "provider (`BlockchainFactory.get_transactions`). No new API integration.")
    if expanded:
        L.append("- The `analyses` table currently holds very few wallets, so the sample was "
                 "**topped up with real 1-hop counterparties** discovered from the seed "
                 "wallet(s)' own transaction history (same provider, real on-chain addresses). "
                 "This is a sampling aid for feature validation only — not a labelling step.")
    L.append("- Features are the existing `MODEL_FEATURES`, extracted verbatim by "
             "`FeatureExtractor` (definitions unchanged).")
    L.append("- No wallet is labelled normal/suspicious. Sanctioned matches are reported as a "
             "count only and are never used as a feature.")
    L.append("")
    L.append("## Sample summary")
    L.append("")
    L.append(f"- wallet source: `{source}`" + (" + counterparty expansion" if expanded else ""))
    L.append(f"- seed wallets (from analyses): {n_seed}")
    L.append(f"- wallets sampled (fetched): {n_sampled}")
    L.append(f"- fetch failures: {n_fetch_errors}")
    L.append(f"- excluded (< {min_tx} tx): {n_small}")
    L.append(f"- **wallets analyzed (feature stats): {n_included}**")
    L.append(f"- per-wallet tx fetch cap: {tx_limit}")
    L.append(f"- chain breakdown: " + (", ".join(f"{k}={v}" for k, v in sorted(chain_breakdown.items())) or "n/a"))
    if sanction_matches is not None:
        L.append(f"- sanctioned matches among sampled wallets: {sanction_matches} "
                 "(reported only; NOT a feature/label)")
    if n_included < MIN_RELIABLE_WALLETS:
        L.append("")
        L.append(f"> **Caveat:** only {n_included} wallet(s) analyzed (< {MIN_RELIABLE_WALLETS}). "
                 "Distribution/correlation results and recommendations are **provisional**.")
    L.append("")

    # Data quality
    tt = dq.total_tx or 1
    L.append("## Data quality (raw transactions)")
    L.append("")
    L.append(f"- total transactions: {dq.total_tx}")
    L.append(f"- `unknown`/empty-address tx: {dq.unknown_addr_tx} ({100*dq.unknown_addr_tx/tt:.1f}%)")
    L.append(f"- missing-timestamp tx: {dq.missing_timestamp_tx} ({100*dq.missing_timestamp_tx/tt:.1f}%)")
    L.append(f"- zero-value tx: {dq.zero_value_tx} ({100*dq.zero_value_tx/tt:.1f}%)")
    L.append(f"- negative-value tx: {dq.negative_value_tx}")
    L.append(f"- duplicate tx-hash (extra) tx: {dq.duplicate_hash_tx} "
             f"(in {dq.wallets_with_duplicate_hash} wallet(s))")
    L.append(f"- large-value tx (> global p99): {dq.large_value_tx} "
             f"(p99={_fmt(dq.global_value_p99)}, max={_fmt(dq.global_value_max)})")
    L.append("")

    # Zero-value investigation
    L.append("## Zero-value transaction investigation")
    L.append("")
    L.append(f"- value == 0: **{inv_pct(zero_inv.zero_tx, zero_inv.total_tx)}** "
             f"({zero_inv.zero_tx}/{zero_inv.total_tx})")
    L.append(f"- value  > 0: {inv_pct(zero_inv.nonzero_tx, zero_inv.total_tx)} "
             f"({zero_inv.nonzero_tx}/{zero_inv.total_tx})")
    zt = zero_inv.zero_tx or 1
    L.append("")
    L.append("Are the zero-value transactions contract/token activity? (inferred **only** from "
             "fields the provider already returns — `fee`, `status`, `to_address`):")
    L.append("")
    L.append(f"- paid gas (`fee > 0`): {zero_inv.zero_with_fee} ({100*zero_inv.zero_with_fee/zt:.1f}% of zero-value) "
             "→ real contract/token interactions, not dust")
    L.append(f"- no fee recorded: {zero_inv.zero_without_fee} ({100*zero_inv.zero_without_fee/zt:.1f}%)")
    L.append(f"- `status == failed`: {zero_inv.zero_failed} ({100*zero_inv.zero_failed/zt:.1f}%)")
    L.append(f"- contract-creation target: {zero_inv.zero_contract_creation}")
    L.append("")
    L.append("> The normalized `Transaction` does not carry input data / method id / ERC-20 "
             "transfer logs (those live on a separate token endpoint the risk pipeline does not "
             "use), so token-vs-plain-contract cannot be classified definitively. A zero native "
             "value with paid gas is, however, characteristic of contract calls / the ETH leg of "
             "token transfers.")
    L.append("")
    if zero_inv.monetary_rel_change:
        L.append(f"### Effect of excluding zero-value tx on monetary features "
                 f"(across {zero_inv.wallets_compared} wallet(s))")
        L.append("")
        L.append("| feature | full mean | zero-excluded mean | relative change |")
        L.append("|---|---:|---:|---:|")
        for name in MONETARY_FEATURES:
            fm = zero_inv.monetary_full.get(name, 0.0)
            nm = zero_inv.monetary_nonzero.get(name, 0.0)
            rc = zero_inv.monetary_rel_change.get(name, 0.0)
            L.append(f"| `{name}` | {_fmt(fm)} | {_fmt(nm)} | {100*rc:+.1f}% |")
        L.append("")
        material = [n for n in MONETARY_FEATURES
                    if abs(zero_inv.monetary_rel_change.get(n, 0.0)) >= ZERO_SENSITIVITY]
        if material:
            L.append(f"**Materially affected (>= {int(ZERO_SENSITIVITY*100)}% change):** "
                     + ", ".join(f"`{n}`" for n in material))
        else:
            L.append("No monetary feature shifted by more than "
                     f"{int(ZERO_SENSITIVITY*100)}% when zero-value tx were excluded.")
        L.append("")
        L.append("_This is an investigation only; the production features still include "
                 "zero-value transactions. No calculation was changed._")
        L.append("")

    # Per-feature stats table
    L.append("## Per-feature statistics (RAW)")
    L.append("")
    L.append("| feature | n | unavail% | zero% | min | median | mean | max | std | p25 | p75 | p90 | p95 | p99 | skew | outlier% |")
    L.append("|" + "---|" * 16)
    for s in stats:
        unavail_pct = 100.0 * s.unavailable / s.n if s.n else 0.0
        zero_pct = 100.0 * s.zeros / s.n if s.n else 0.0
        L.append(
            f"| `{s.name}` | {s.n} | {unavail_pct:.0f}% | {zero_pct:.0f}% | {_fmt(s.minimum)} | "
            f"{_fmt(s.median)} | {_fmt(s.mean)} | {_fmt(s.maximum)} | {_fmt(s.std)} | "
            f"{_fmt(s.p25)} | {_fmt(s.p75)} | {_fmt(s.p90)} | {_fmt(s.p95)} | {_fmt(s.p99)} | "
            f"{s.skew:.2f} | {100*s.outlier_ratio:.0f}% |"
        )
    L.append("")

    # Flags
    const = [s.name for s in stats if s.is_constant]
    near = [s.name for s in stats if s.is_near_constant and not s.is_constant]
    skewed = [s.name for s in stats if s.is_highly_skewed]
    outliers = [s.name for s in stats if s.is_outlier_dominated]
    zero_dom = [s.name for s in stats if s.n and (s.zeros / s.n) >= 0.5]
    L.append("## Flags")
    L.append("")
    L.append(f"- constant: {', '.join(f'`{x}`' for x in const) if const else 'none'}")
    L.append(f"- near-constant: {', '.join(f'`{x}`' for x in near) if near else 'none'}")
    L.append(f"- highly skewed (|skew| >= {HIGH_SKEW_ABS}): "
             + (', '.join(f'`{x}`' for x in skewed) if skewed else 'none'))
    L.append(f"- outlier-dominated (> {int(HIGH_OUTLIER_RATIO*100)}%): "
             + (', '.join(f'`{x}`' for x in outliers) if outliers else 'none'))
    L.append(f"- zero-dominated (>= 50% of wallets zero): "
             + (', '.join(f'`{x}`' for x in zero_dom) if zero_dom else 'none'))
    L.append("")

    # Correlations
    L.append(f"## High feature correlations (|r| >= {HIGH_CORR_ABS})")
    L.append("")
    if not corr_pairs:
        L.append("None above threshold" + (" (need >= 3 wallets)." if n_included < 3 else "."))
    else:
        L.append("| r | feature A | feature B |")
        L.append("|---:|---|---|")
        for a, b, c in corr_pairs:
            L.append(f"| {c:+.3f} | `{a}` | `{b}` |")
    L.append("")
    L.append("_Full 17x17 matrix can be recomputed from the `--csv` export._")
    L.append("")

    # Recommendations
    L.append("## Per-feature recommendation (non-binding)")
    L.append("")
    L.append("| feature | verdict | reason |")
    L.append("|---|---|---|")
    for name in MODEL_FEATURES:
        verdict, reason = recs[name]
        L.append(f"| `{name}` | {verdict} | {reason} |")
    L.append("")
    L.append("_Nothing was removed or reworked. These are inputs for a human decision before "
             "the next ML-training phase._")
    L.append("")

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(L), encoding="utf-8")
    print(f"\nMarkdown report written: {p}")


def inv_pct(x: int, total: int) -> str:
    return f"{100.0 * x / total:.1f}%" if total else "0.0%"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect behavioral MODEL_FEATURES on real data")
    ap.add_argument("--source", choices=["analyses", "file", "csv", "self-test"], default="analyses")
    ap.add_argument("--addresses-file", help="for --source file: address[,chain] per line")
    ap.add_argument("--tx-csv", help="for --source csv: Etherscan-style transaction export")
    ap.add_argument("--chain", help="default/filter chain")
    ap.add_argument("--limit", type=int, default=200, help="max wallets to sample (legacy)")
    ap.add_argument("--wallets", type=int, default=None,
                    help="target number of wallets to analyze (e.g. 30); overrides --limit")
    ap.add_argument("--expand-counterparties", action="store_true",
                    help="if the analyses table is too small, top up the real sample with "
                         "1-hop counterparties discovered from the seed wallets' transactions")
    ap.add_argument("--expand-buffer", type=int, default=15,
                    help="extra counterparties to fetch beyond the target (they may not all qualify)")
    ap.add_argument("--max-fetch", type=int, default=80, help="hard cap on total wallets fetched")
    ap.add_argument("--min-transactions", type=int, default=settings.ML_MIN_TRANSACTIONS)
    ap.add_argument("--tx-limit", type=int, default=100, help="max tx fetched per wallet")
    ap.add_argument("--concurrency", type=int, default=5, help="concurrent API fetches")
    ap.add_argument("--fetch-delay", type=float, default=0.0,
                    help="seconds to wait after each fetch (rate-limit politeness)")
    ap.add_argument("--csv", help="optional CSV output path (wallet + raw features)")
    ap.add_argument("--report-md", help="optional Markdown report output path")
    ap.add_argument("--self-test-normal", type=int, default=50)
    ap.add_argument("--self-test-anomalous", type=int, default=5)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    min_tx = max(1, args.min_transactions)
    target = args.wallets if args.wallets is not None else args.limit

    # Silence the dev engine's SQL echo (echo=True in development re-enables
    # INFO logging on import) so the report stays readable.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)
    try:
        from src.database.session import engine as _engine
        _engine.echo = False
    except Exception:
        pass

    # 1) Gather wallet records (address, chain, transactions).
    n_seed = 0
    expanded = False
    if args.source == "self-test":
        print("Building SYNTHETIC self-test records (offline, not real data)...")
        records = build_self_test_records(
            args.self_test_normal, args.self_test_anomalous, args.seed
        )
        sampled_wallets = [(r.address, r.chain) for r in records]
        n_seed = len(records)
    elif args.source == "csv":
        if not args.tx_csv:
            print("ERROR: --source csv requires --tx-csv", file=sys.stderr)
            return 2
        chain = args.chain or "ethereum"
        print(f"Loading transactions from CSV and grouping by wallet: {args.tx_csv}")
        records = load_records_from_tx_csv(args.tx_csv, chain)
        # Honor the wallet cap deterministically (most-active first).
        records = records[:target]
        sampled_wallets = [(r.address, r.chain) for r in records]
        n_seed = len(records)
    else:
        if args.source == "file":
            if not args.addresses_file:
                print("ERROR: --source file requires --addresses-file", file=sys.stderr)
                return 2
            seed_wallets = load_wallets_from_file(args.addresses_file, args.chain)
        else:  # analyses
            try:
                seed_wallets = load_wallets_from_analyses(args.chain, max(target, args.limit))
            except Exception as exc:
                print(f"ERROR reading analyses table: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
                return 2

        seed_wallets = seed_wallets[:target]
        n_seed = len(seed_wallets)
        if not seed_wallets:
            print("No wallets found from the selected source.")
            print("The analyses table may be empty; try --source file with a wallet list.")
            return 0

        print(f"Fetching transactions for {len(seed_wallets)} seed wallet(s) "
              f"via the blockchain API layer (tx-limit={args.tx_limit})...")
        records = asyncio.run(
            fetch_wallets(seed_wallets, args.tx_limit, args.concurrency, args.fetch_delay)
        )

        # Optional real-sample enlargement via 1-hop counterparties.
        qualified = sum(
            1 for r in records
            if r.fetch_error is None and len(r.transactions) >= min_tx
        )
        if args.expand_counterparties and qualified < target:
            known = {normalize_address(a, c) for a, c in seed_wallets}
            candidates = discover_counterparties(records, exclude_norm=known)
            need = target - qualified
            budget = min(len(candidates), need + args.expand_buffer,
                         max(0, args.max_fetch - len(records)))
            to_fetch = candidates[:budget]
            if to_fetch:
                expanded = True
                print(f"analyses sample too small ({qualified} qualified). Expanding with "
                      f"{len(to_fetch)} real 1-hop counterparties (existing provider)...")
                extra = asyncio.run(
                    fetch_wallets(to_fetch, args.tx_limit, args.concurrency, args.fetch_delay)
                )
                records.extend(extra)
        sampled_wallets = [(r.address, r.chain) for r in records]

    n_fetch_errors = sum(1 for r in records if r.fetch_error is not None)
    if n_fetch_errors:
        print(f"NOTE: {n_fetch_errors} wallet(s) failed to fetch (network/API/invalid).")
        for r in records[:10]:
            if r.fetch_error:
                print(f"   - {r.chain}:{r.address[:14]}... -> {r.fetch_error}")

    # 2) Extract RAW features for wallets meeting the min-transaction bar.
    #    Deterministic order (seeds first, then discovered), capped to target.
    extractor = FeatureExtractor(min_transactions=min_tx)
    feature_rows: List[Dict[str, float]] = []
    wallets_features: List[Tuple[str, str, Dict[str, float]]] = []
    unavailable_counts: Dict[str, int] = {n: 0 for n in MODEL_FEATURES}
    included_records: List[WalletRecord] = []
    chain_breakdown: Dict[str, int] = {}
    n_small = 0

    for rec in records:
        if rec.fetch_error is not None:
            continue
        if len(rec.transactions) < min_tx:
            n_small += 1
            continue
        if len(feature_rows) >= target:
            break  # honor --wallets cap
        wf = extractor.extract(rec.address, rec.chain, rec.transactions)
        raw = wf.raw_feature_dict()
        feature_rows.append(raw)
        wallets_features.append((rec.address, rec.chain, raw))
        included_records.append(rec)
        chain_breakdown[rec.chain] = chain_breakdown.get(rec.chain, 0) + 1
        for name in wf.incomplete_features:
            if name in unavailable_counts:
                unavailable_counts[name] += 1

    # 3) Stats + data quality + correlations + zero-value + recommendations.
    stats = compute_feature_stats(feature_rows, unavailable_counts)
    dq = compute_data_quality(included_records)
    corr_pairs, _matrix = top_correlations(feature_rows)
    zero_inv = investigate_zero_value(included_records, extractor, min_tx)
    n_included = len(feature_rows)
    recs = recommend_features(stats, corr_pairs, zero_inv, n_included)
    sanction_matches = (
        None if args.source == "self-test"
        else count_sanction_matches(sampled_wallets)
    )

    # 4) Report (existing console report preserved, then new sections).
    print_report(
        source=args.source,
        n_sampled=len(sampled_wallets),
        n_fetch_errors=n_fetch_errors,
        n_small=n_small,
        min_tx=min_tx,
        stats=stats,
        dq=dq,
        corr_pairs=corr_pairs,
        sanction_matches=sanction_matches,
    )
    if n_included > 0:
        print_zero_value(zero_inv)
        print_recommendations(recs)

    if args.csv and wallets_features:
        write_csv(args.csv, wallets_features)

    if args.report_md and n_included > 0:
        write_markdown_report(
            args.report_md,
            source=args.source,
            expanded=expanded,
            n_seed=n_seed,
            n_sampled=len(sampled_wallets),
            n_fetch_errors=n_fetch_errors,
            n_small=n_small,
            n_included=n_included,
            min_tx=min_tx,
            tx_limit=args.tx_limit,
            chain_breakdown=chain_breakdown,
            stats=stats,
            dq=dq,
            zero_inv=zero_inv,
            corr_pairs=corr_pairs,
            recs=recs,
            sanction_matches=sanction_matches,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
