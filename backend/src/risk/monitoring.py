"""Population drift monitoring for the served risk model.

A supervised risk model is only meaningful on the population it was fitted
on. The training set here is a *sample* of a much larger, moving world:
wallets are scored as they are observed, and the mix of what gets scored
changes with the mix of what exists on-chain — a new exchange integration,
a sanctions-list refresh, a chain reorg, a burst of scripted activity. When
the live score distribution walks away from the distribution the model was
trained on, every downstream number (PR-AUC, the probability attached to a
score, the "top of the list" that an analyst triages) becomes quietly
wrong. The model keeps producing confident scores; they are just about a
different population than the one it learned.

Nothing in the current pipeline notices this. The training report describes
the model *at training time*, and the serving path reports the model's
opinion on the present. The gap between the two is invisible unless it is
measured.

This module supplies that measurement, with two complementary statistics:

* **Population Stability Index (PSI)** — compares the *shape* of the score
  distribution against a reference by splitting it into quantile bins taken
  from the reference itself, and measuring how much mass moved between
  bins. PSI is the standard currency of drift dashboards: below ~0.1 the
  population is broadly stable, above ~0.25 it has moved enough that the
  model should not be trusted without a look.
* **Kolmogorov–Smirnov distance** — the supremum difference between the two
  empirical CDFs. It is rank-based, needs no binning, and is far more
  sensitive to a shift in the *tail* than PSI is, because a bin that merely
  gains mass at its edge is invisible to PSI but not to KS.

Both are reported together: PSI is the more interpretable number and the one
operators are used to reading, KS is the more sensitive one and the one that
catches subtle tail shifts. A report that quotes only one of them is
quoting half the evidence.

The reference distribution is stored as an **evenly spaced quantile grid**
alongside the model artifact, rather than as the raw training scores. Raw
scores would bloat the bundle and, more importantly, would leak training
labels into the serving path. A 100-point quantile grid is enough to
reconstruct the reference distribution faithfully for these two statistics
and is safe to persist next to a model that is being served.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from src.risk.diagnostics import ks_statistic
from src.utils.logger import logger

__all__ = [
    "DEFAULT_REFERENCE_QUANTILE_POINTS",
    "DriftMonitor",
    "DriftReport",
    "population_stability_index",
    "score_distribution_ks",
]

# Number of evenly spaced quantiles persisted alongside a model to describe
# the score distribution it was fitted on. 100 points resolve the shape of
# the distribution well below the resolution of either drift statistic.
DEFAULT_REFERENCE_QUANTILE_POINTS = 100

# Probability assigned to a bin with no mass, so that the log-ratio in the
# PSI sum stays finite. Without it a single empty bin contributes an
# infinite term to a statistic that is supposed to be a bounded distance.
_BIN_EPSILON = 1e-6

# Percentile grid reported for plotting: the deciles plus both endpoints.
_DECILE_PERCENTILES = list(range(0, 101, 10))


def _clean(values: Optional[Sequence[float]]) -> np.ndarray:
    """Coerce a sequence of scores to a finite 1-D float array."""
    if values is None:
        return np.array([], dtype=float)
    if isinstance(values, np.ndarray):
        array = values.astype(float, copy=False).ravel()
    else:
        array = np.asarray([float(v) for v in values], dtype=float)
    return array[np.isfinite(array)]


def _quantile_grid(values: np.ndarray, points: int) -> np.ndarray:
    """Evenly spaced quantiles of a distribution."""
    if values.size == 0:
        return np.array([], dtype=float)
    count = max(2, int(points))
    return np.asarray(
        np.quantile(values, np.linspace(0.0, 1.0, count)), dtype=float
    )


def _bin_edges(reference: np.ndarray, bins: int) -> np.ndarray:
    """Quantile bin edges derived from the *reference* distribution.

    The outer edges are clipped to +/- infinity so that a current-batch value
    falling outside the reference range still lands in a bin instead of
    being dropped. Dropping those values would silently hide the very
    population shift the statistic is supposed to detect: a score
    distribution that has moved past the edge of the training range is the
    clearest possible sign of drift.

    Duplicate quantile edges (which happen when the reference is heavily
    tied, e.g. many identical scores) are collapsed, because a bin with
    zero width cannot hold any mass.
    """
    count = max(2, int(bins))
    inner = np.quantile(reference, np.linspace(0.0, 1.0, count))
    unique_inner = np.unique(inner.astype(float))
    if unique_inner.size <= 1:
        # A constant reference has no internal structure to bin on.
        return np.array([-np.inf, np.inf], dtype=float)
    interior = unique_inner[1:-1]
    return np.concatenate(
        [np.array([-np.inf], dtype=float), interior, np.array([np.inf], dtype=float)]
    )


def population_stability_index(
    reference: Sequence[float],
    current: Sequence[float],
    bins: int = 10,
) -> float:
    """Population Stability Index between a reference and a current batch.

    The reference is split into equal-frequency bins at its own quantiles,
    and the current batch is counted into the same bins. The PSI is the
    sum over bins of the KL-style divergence

    .. math::

        PSI = \\sum_i (c_i - r_i) \\cdot \\ln\\frac{c_i}{r_i}

    where ``r_i`` and ``c_i`` are the reference and current proportions of
    bin ``i``.

    Args:
        reference: The reference score distribution (the population the
            model was fitted on).
        current: The live score distribution to compare against it.
        bins: Number of equal-frequency bins taken from the reference.

    Returns:
        The PSI as a non-negative float. Zero when the two distributions
        are identical, zero when either input is empty, and zero for a
        degenerate reference that admits no internal bins.
    """
    ref = _clean(reference)
    cur = _clean(current)
    if ref.size == 0 or cur.size == 0:
        return 0.0

    edges = _bin_edges(ref, bins)
    ref_counts, _ = np.histogram(ref, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)

    ref_total = float(ref_counts.sum())
    cur_total = float(cur_counts.sum())
    if ref_total <= 0 or cur_total <= 0:
        return 0.0

    ref_share = np.clip(ref_counts / ref_total, _BIN_EPSILON, None)
    cur_share = np.clip(cur_counts / cur_total, _BIN_EPSILON, None)

    psi = float(np.sum((cur_share - ref_share) * np.log(cur_share / ref_share)))
    if not np.isfinite(psi):
        return 0.0
    return max(0.0, psi)


def score_distribution_ks(reference: Sequence[float], current: Sequence[float]) -> float:
    """Two-sample Kolmogorov–Smirnov distance between two score samples.

    Thin wrapper around :func:`src.risk.diagnostics.ks_statistic` so that
    the drift monitor and the label-confound diagnostics cannot drift apart
    in their definition of the statistic.

    Args:
        reference: The reference score distribution.
        current: The live score distribution.

    Returns:
        The KS distance in ``[0, 1]``; zero when either sample is empty.
    """
    return float(ks_statistic(_clean(reference), _clean(current)))


@dataclass
class DriftReport:
    """The outcome of one drift comparison.

    Attributes:
        status: ``"ok"``, ``"warning"`` or ``"alert"``.
        psi: Population Stability Index of the comparison.
        ks: Kolmogorov–Smirnov distance of the comparison.
        n_reference: Number of reference values used.
        n_current: Number of live values used.
        psi_threshold: PSI warning threshold in force.
        psi_alert_threshold: PSI alert threshold in force.
        ks_threshold: KS warning threshold in force.
        ks_alert_threshold: KS alert threshold in force.
        flags: Names of the specific metrics that tripped.
        message: One human-readable sentence describing the outcome.
        note: Why the comparison was not meaningful, when it was not.
        reference_quantiles: Decile grid of the reference distribution.
        current_quantiles: Decile grid of the live distribution.
    """

    status: str = "ok"
    psi: float = 0.0
    ks: float = 0.0
    n_reference: int = 0
    n_current: int = 0
    psi_threshold: float = 0.10
    psi_alert_threshold: float = 0.25
    ks_threshold: float = 0.10
    ks_alert_threshold: float = 0.20
    flags: List[str] = field(default_factory=list)
    message: str = ""
    note: str = ""
    reference_quantiles: List[float] = field(default_factory=list)
    current_quantiles: List[float] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-serialisable representation of the report."""
        return {
            "status": self.status,
            "psi": round(float(self.psi), 6),
            "ks": round(float(self.ks), 6),
            "n_reference": int(self.n_reference),
            "n_current": int(self.n_current),
            "psi_threshold": float(self.psi_threshold),
            "psi_alert_threshold": float(self.psi_alert_threshold),
            "ks_threshold": float(self.ks_threshold),
            "ks_alert_threshold": float(self.ks_alert_threshold),
            "flags": list(self.flags),
            "message": self.message,
            "note": self.note,
            "reference_quantiles": [round(float(v), 6) for v in self.reference_quantiles],
            "current_quantiles": [round(float(v), 6) for v in self.current_quantiles],
        }


class DriftMonitor:
    """Compare live score batches against a stored reference distribution.

    The monitor holds the reference distribution it was built from together
    with the quantile grid of that distribution — the grid is what gets
    persisted next to the model artifact, so that a serving process can
    rebuild an equivalent monitor with
    :meth:`from_reference_quantiles` without ever holding the raw training
    scores.

    Args:
        reference_scores: The reference score distribution.
        bins: Number of equal-frequency bins used by the PSI.
        psi_warning: PSI at or above which the population is flagged.
        psi_alert: PSI at or above which the population is considered to
            have drifted materially.
        ks_warning: KS distance at or above which the population is flagged.
        ks_alert: KS distance at or above which the population is considered
            to have drifted materially.
        reference_quantile_points: Number of evenly spaced quantiles of the
            reference that are stored (and persisted) with the monitor.
    """

    def __init__(
        self,
        reference_scores: Sequence[float],
        bins: int = 10,
        psi_warning: float = 0.10,
        psi_alert: float = 0.25,
        ks_warning: float = 0.10,
        ks_alert: float = 0.20,
        reference_quantile_points: int = DEFAULT_REFERENCE_QUANTILE_POINTS,
    ) -> None:
        self.bins = max(2, int(bins))
        self.psi_warning = float(psi_warning)
        self.psi_alert = float(psi_alert)
        self.ks_warning = float(ks_warning)
        self.ks_alert = float(ks_alert)
        self.reference_quantile_points = max(
            2, int(reference_quantile_points)
        )

        self._reference = _clean(reference_scores)
        self._reference_quantiles = _quantile_grid(
            self._reference, self.reference_quantile_points
        )

    # -- properties ---------------------------------------------------------

    @property
    def reference_quantiles(self) -> List[float]:
        """The persisted quantile grid of the reference distribution."""
        return [float(v) for v in self._reference_quantiles]

    @property
    def n_reference(self) -> int:
        """Number of reference values behind this monitor."""
        return int(self._reference.size)

    # -- construction -------------------------------------------------------

    @classmethod
    def from_reference_quantiles(
        cls,
        quantiles: Sequence[float],
        bins: int = 10,
        psi_warning: float = 0.10,
        psi_alert: float = 0.25,
        ks_warning: float = 0.10,
        ks_alert: float = 0.20,
        reference_quantile_points: int = DEFAULT_REFERENCE_QUANTILE_POINTS,
    ) -> "DriftMonitor":
        """Rebuild a monitor from a persisted quantile grid alone.

        This is the serving path: the process that scores wallets holds the
        model bundle, not the training set, and the bundle carries the
        reference quantile grid rather than the raw training scores. The
        grid is treated as the reference sample for the comparison, which
        is a faithful stand-in for the distribution it summarises.

        Args:
            quantiles: The persisted, evenly spaced quantile grid.
            bins: Number of equal-frequency bins used by the PSI.
            psi_warning: PSI warning threshold.
            psi_alert: PSI alert threshold.
            ks_warning: KS warning threshold.
            ks_alert: KS alert threshold.
            reference_quantile_points: Retained for symmetry with the
                constructor; the supplied grid is stored verbatim.

        Returns:
            A monitor ready to be used for :meth:`check`.

        Raises:
            ValueError: If no usable quantiles were supplied.
        """
        grid = _clean(quantiles)
        if grid.size == 0:
            raise ValueError(
                "Cannot build a drift monitor from an empty reference "
                "quantile grid"
            )
        monitor = cls(
            grid,
            bins=bins,
            psi_warning=psi_warning,
            psi_alert=psi_alert,
            ks_warning=ks_warning,
            ks_alert=ks_alert,
            reference_quantile_points=reference_quantile_points,
        )
        # Keep the supplied grid verbatim: re-quantiling a quantile grid is
        # lossy and the caller persisted a specific one.
        monitor._reference_quantiles = grid
        return monitor

    # -- comparison ---------------------------------------------------------

    def check(self, scores: Sequence[float]) -> DriftReport:
        """Compare a live batch of scores against the reference.

        Args:
            scores: The live score batch.

        Returns:
            A :class:`DriftReport` carrying the two statistics, the
            assigned status, the flags that tripped, and a human-readable
            message.
        """
        current = _clean(scores)

        note = self._degenerate_note(current)
        if note:
            logger.info(f"Drift comparison not meaningful: {note}")
            return DriftReport(
                status="ok",
                psi=0.0,
                ks=0.0,
                n_reference=self.n_reference,
                n_current=int(current.size),
                psi_threshold=self.psi_warning,
                psi_alert_threshold=self.psi_alert,
                ks_threshold=self.ks_warning,
                ks_alert_threshold=self.ks_alert,
                flags=[],
                message=(
                    "Drift was not evaluated because the comparison would "
                    "not be meaningful for this batch."
                ),
                note=note,
                reference_quantiles=self._deciles(self._reference),
                current_quantiles=self._deciles(current),
            )

        psi = population_stability_index(self._reference, current, bins=self.bins)
        ks = score_distribution_ks(self._reference, current)

        flags: List[str] = []
        if psi >= self.psi_alert:
            flags.append("psi_above_alert_threshold")
        elif psi >= self.psi_warning:
            flags.append("psi_above_warning_threshold")
        if ks >= self.ks_alert:
            flags.append("ks_above_alert_threshold")
        elif ks >= self.ks_warning:
            flags.append("ks_above_warning_threshold")

        if psi >= self.psi_alert or ks >= self.ks_alert:
            status = "alert"
        elif psi >= self.psi_warning or ks >= self.ks_warning:
            status = "warning"
        else:
            status = "ok"

        message = self._message(status, psi, ks)
        if status != "ok":
            logger.warning(
                f"Score distribution drift ({status}): {message} "
                f"[{', '.join(flags)}]"
            )

        return DriftReport(
            status=status,
            psi=psi,
            ks=ks,
            n_reference=self.n_reference,
            n_current=int(current.size),
            psi_threshold=self.psi_warning,
            psi_alert_threshold=self.psi_alert,
            ks_threshold=self.ks_warning,
            ks_alert_threshold=self.ks_alert,
            flags=flags,
            message=message,
            note="",
            reference_quantiles=self._deciles(self._reference),
            current_quantiles=self._deciles(current),
        )

    # -- helpers ------------------------------------------------------------

    def _degenerate_note(self, current: np.ndarray) -> str:
        """Explain why a comparison would not be meaningful, if it would not."""
        if current.size == 0:
            return "the current score batch is empty"
        if current.size == 1:
            return "the current score batch contains a single value"
        if bool(np.all(current == current[0])):
            return "every value in the current score batch is identical"
        reference = self._reference
        if reference.size == 0:
            return "no reference distribution is available"
        if reference.size == 1 or bool(np.all(reference == reference[0])):
            return "the reference distribution is degenerate"
        return ""

    @staticmethod
    def _deciles(values: np.ndarray) -> List[float]:
        """Decile grid (0th..100th percentile) of a distribution."""
        if values.size == 0:
            return []
        return [
            float(np.percentile(values, p)) for p in _DECILE_PERCENTILES
        ]

    @staticmethod
    def _message(status: str, psi: float, ks: float) -> str:
        """One sentence describing the comparison outcome."""
        if status == "alert":
            return (
                f"The live score distribution has drifted materially from the "
                f"training reference (PSI {psi:.3f}, KS {ks:.3f}); the model "
                "should not be trusted without retraining or an explicit "
                "review."
            )
        if status == "warning":
            return (
                f"The live score distribution has drifted from the training "
                f"reference (PSI {psi:.3f}, KS {ks:.3f}); the shift is worth "
                "investigating before the scores are relied upon."
            )
        return (
            f"The live score distribution matches the training reference "
            f"(PSI {psi:.3f}, KS {ks:.3f}); no drift detected."
        )
