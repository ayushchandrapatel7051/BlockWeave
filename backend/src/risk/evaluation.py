"""Evaluation metrics for the behavioral risk model.

The risk population is heavily imbalanced: confirmed-risk addresses are a
tiny minority of any realistic sample, and the model's output is used to
*rank* wallets for investigation rather than to make binary calls. Plain
accuracy is therefore meaningless here — a model that flags nothing scores
99.9% accuracy on a 0.1%-positive population.

This module implements the metric set that actually matters for that use
case:

* **PR-AUC / average precision** — the ranking quality of the score.
* **Precision@k / Recall@k** — "if an investigator looks at the top k
  wallets, how many are true positives / how many true positives did we
  surface?"
* **Lift** — precision@k relative to the base rate.
* **Brier score** and **Expected Calibration Error** — whether the
  *probability* attached to a score is trustworthy, which is what lets an
  analyst triage by confidence.
* **Calibration table** — observed frequency per probability bucket.

Everything here is pure, deterministic and dependency-light (numpy only) so
it can be used both in the training pipeline and in the unit tests.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

__all__ = [
    "binary_classification_report",
    "bootstrap_pr_auc_ci",
    "calibration_table",
    "expected_calibration_error",
    "lift_at_k",
    "precision_at_k",
    "recall_at_k",
    "recommend_thresholds",
    "safe_div",
    "select_threshold",
    "threshold_for_capacity",
]


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Division that never raises and never returns NaN/inf."""
    try:
        if denominator == 0:
            return default
        value = float(numerator) / float(denominator)
    except (TypeError, ValueError, ZeroDivisionError):
        return default
    if not np.isfinite(value):
        return default
    return value


def _as_arrays(
    y_true: Sequence[int], y_score: Sequence[float]
) -> "tuple[np.ndarray, np.ndarray]":
    true_arr = np.asarray(list(y_true), dtype=float)
    score_arr = np.asarray(list(y_score), dtype=float)
    if true_arr.shape[0] != score_arr.shape[0]:
        raise ValueError(
            f"y_true ({true_arr.shape[0]}) and y_score "
            f"({score_arr.shape[0]}) must have the same length"
        )
    if true_arr.size == 0:
        raise ValueError("Cannot evaluate on an empty sample")
    # Guard against NaN/inf sneaking in from an upstream pipeline.
    score_arr = np.nan_to_num(score_arr, nan=0.0, posinf=1.0, neginf=0.0)
    true_arr = np.nan_to_num(true_arr, nan=0.0, posinf=1.0, neginf=0.0)
    return true_arr, score_arr


def precision_at_k(
    y_true: Sequence[int], y_score: Sequence[float], k: int
) -> float:
    """Precision among the ``k`` highest-scoring samples.

    ``k`` is clipped to the sample size. Returns 0.0 for an empty sample.
    """
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n = true_arr.shape[0]
    k = int(max(1, min(int(k), n)))
    order = np.argsort(-score_arr, kind="stable")[:k]
    return safe_div(float(true_arr[order].sum()), float(k))


def recall_at_k(y_true: Sequence[int], y_score: Sequence[float], k: int) -> float:
    """Fraction of all positives captured within the top ``k`` scores."""
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n = true_arr.shape[0]
    k = int(max(1, min(int(k), n)))
    total_positives = float(true_arr.sum())
    if total_positives <= 0:
        return 0.0
    order = np.argsort(-score_arr, kind="stable")[:k]
    return safe_div(float(true_arr[order].sum()), total_positives)


def lift_at_k(
    y_true: Sequence[int], y_score: Sequence[float], k: int
) -> float:
    """Precision@k relative to the positive base rate.

    A lift of 1.0 means the top-k is no better than random ordering; a lift
    of 10 means it is ten times richer in positives than the population.
    """
    true_arr, score_arr = _as_arrays(y_true, y_score)
    base_rate = safe_div(float(true_arr.sum()), float(true_arr.shape[0]))
    if base_rate <= 0:
        return 0.0
    return safe_div(precision_at_k(true_arr, score_arr, k), base_rate)


def calibration_table(
    y_true: Sequence[int],
    y_score: Sequence[float],
    n_bins: int = 10,
) -> List[Dict[str, Any]]:
    """Observed positive rate per probability bucket.

    Buckets are uniform-width over [0, 1]. Each row reports the bucket
    bounds, how many samples fell in it, the mean predicted probability and
    the observed positive rate. A well-calibrated model has
    ``mean_predicted`` close to ``observed_rate`` in every populated bucket.
    """
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n_bins = int(max(2, n_bins))
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rows: List[Dict[str, Any]] = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        # Right-closed on the upper edge except for the final bucket, so a
        # score of exactly 1.0 lands in the last bucket.
        if i == n_bins - 1:
            mask = (score_arr >= lo) & (score_arr <= hi)
        else:
            mask = (score_arr >= lo) & (score_arr < hi)
        count = int(mask.sum())
        rows.append(
            {
                "bin_lower": round(float(lo), 4),
                "bin_upper": round(float(hi), 4),
                "count": count,
                "mean_predicted": (
                    round(float(score_arr[mask].mean()), 4) if count else None
                ),
                "observed_rate": (
                    round(float(true_arr[mask].mean()), 4) if count else None
                ),
            }
        )
    return rows


def expected_calibration_error(
    y_true: Sequence[int],
    y_score: Sequence[float],
    n_bins: int = 10,
) -> float:
    """Sample-weighted mean absolute gap between predicted and observed rate."""
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n = true_arr.shape[0]
    n_bins = int(max(2, n_bins))
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        if i == n_bins - 1:
            mask = (score_arr >= lo) & (score_arr <= hi)
        else:
            mask = (score_arr >= lo) & (score_arr < hi)
        count = int(mask.sum())
        if count == 0:
            continue
        weight = count / n
        gap = abs(float(score_arr[mask].mean()) - float(true_arr[mask].mean()))
        ece += weight * gap
    return float(ece)


def _average_precision(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Average precision, matching sklearn's ``average_precision_score``.

    Ties are resolved by *group*, not by position: every sample that shares
    a score is ranked together, and the precision of the group is what gets
    credited. Crediting each positive with the precision at its own
    position inside a tie group makes the result depend on the arbitrary
    input order and inflates it — with all four samples tied, the score
    would come out as 1.0 instead of the base rate.
    """
    positives = float(y_true.sum())
    if positives <= 0:
        return 0.0

    order = np.argsort(-y_score, kind="stable")
    truth = y_true[order]
    scores = y_score[order]

    # The end index of every group of equal scores.
    group_ends = np.flatnonzero(
        np.append(scores[1:] != scores[:-1], True)
    )

    cumulative = np.cumsum(truth)
    total = np.arange(1, truth.shape[0] + 1, dtype=float)
    precision = cumulative[group_ends] / total[group_ends]
    recall = cumulative[group_ends] / positives

    recall_previous = np.append(0.0, recall[:-1])
    return float(((recall - recall_previous) * precision).sum())


def _roc_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Rank-based ROC AUC (ties averaged)."""
    positives = float(y_true.sum())
    negatives = float(y_true.shape[0] - positives)
    if positives <= 0 or negatives <= 0:
        return 0.0
    order = np.argsort(y_score, kind="stable")
    sorted_scores = y_score[order]
    ranks = np.empty(y_score.shape[0], dtype=float)
    i = 0
    while i < sorted_scores.shape[0]:
        j = i
        while j + 1 < sorted_scores.shape[0] and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    pos_rank_sum = float(ranks[y_true == 1].sum())
    return float((pos_rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives))


def bootstrap_pr_auc_ci(
    y_true: Sequence[int],
    y_score: Sequence[float],
    n_bootstrap: int = 500,
    confidence: float = 0.95,
    random_state: int = 42,
) -> Dict[str, Any]:
    """Bootstrap confidence interval for the average precision.

    A PR-AUC computed on a few dozen weakly labelled samples is a point
    estimate with a wide error bar, and quoting it without one invites the
    reader to treat a noisy number as a stable one. The interval is
    computed by resampling the (label, score) pairs with replacement — the
    pairs are resampled together, because the pairing *is* the observation.

    Args:
        y_true: Binary labels.
        y_score: Predicted scores.
        n_bootstrap: Number of bootstrap resamples.
        confidence: Confidence level of the interval.
        random_state: Seed, so the interval is reproducible.

    Returns:
        A dict with the point estimate, the interval bounds and the number
        of usable resamples. Degenerate inputs return ``None`` bounds.
    """
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n = int(true_arr.shape[0])
    point = _average_precision(true_arr, score_arr)

    if n < 10 or int(true_arr.sum()) < 2:
        return {
            "pr_auc": round(point, 6),
            "ci_low": None,
            "ci_high": None,
            "confidence": confidence,
            "n_bootstrap": 0,
            "note": "Too few samples or positives for a bootstrap interval",
        }

    rng = np.random.default_rng(random_state)
    samples: List[float] = []
    for _ in range(int(n_bootstrap)):
        indices = rng.integers(0, n, size=n)
        resampled_true = true_arr[indices]
        if resampled_true.sum() == 0:
            continue  # a resample with no positives has no PR-AUC
        samples.append(_average_precision(resampled_true, score_arr[indices]))

    if not samples:
        return {
            "pr_auc": round(point, 6),
            "ci_low": None,
            "ci_high": None,
            "confidence": confidence,
            "n_bootstrap": 0,
            "note": "No usable bootstrap resamples",
        }

    alpha = (1.0 - float(confidence)) / 2.0
    low = float(np.quantile(samples, alpha))
    high = float(np.quantile(samples, 1.0 - alpha))
    return {
        "pr_auc": round(point, 6),
        "ci_low": round(low, 6),
        "ci_high": round(high, 6),
        "confidence": confidence,
        "n_bootstrap": len(samples),
    }


def binary_classification_report(
    y_true: Sequence[int],
    y_score: Sequence[float],
    threshold: float = 0.5,
    ks: Optional[Sequence[int]] = None,
    n_calibration_bins: int = 10,
) -> Dict[str, Any]:
    """Full evaluation report for a risk-ranking model.

    Args:
        y_true: Binary labels (1 = confirmed-risk, 0 = benign).
        y_score: Predicted scores/probabilities in [0, 1] (higher = riskier).
        threshold: Decision threshold used for the confusion matrix.
        ks: Cut-offs for precision/recall/lift. Defaults to a sensible
            spread covering both absolute and relative depths.
        n_calibration_bins: Number of uniform probability buckets.

    Returns:
        A JSON-serializable dictionary of metrics.
    """
    true_arr, score_arr = _as_arrays(y_true, y_score)
    n = int(true_arr.shape[0])
    positives = int(true_arr.sum())

    if ks is None:
        ks = sorted({min(n, k) for k in (10, 25, 50, 100, max(1, n // 10))})

    predicted = (score_arr >= float(threshold)).astype(float)
    tp = float(((predicted == 1.0) & (true_arr == 1.0)).sum())
    fp = float(((predicted == 1.0) & (true_arr == 0.0)).sum())
    fn = float(((predicted == 0.0) & (true_arr == 1.0)).sum())
    tn = float(((predicted == 0.0) & (true_arr == 0.0)).sum())

    brier = float(np.mean((score_arr - true_arr) ** 2))

    report: Dict[str, Any] = {
        "n_samples": n,
        "n_positive": positives,
        "n_negative": n - positives,
        "positive_rate": round(safe_div(positives, n), 6),
        "threshold": float(threshold),
        "pr_auc": round(_average_precision(true_arr, score_arr), 6),
        "roc_auc": round(_roc_auc(true_arr, score_arr), 6),
        "brier_score": round(brier, 6),
        "expected_calibration_error": round(
            expected_calibration_error(true_arr, score_arr, n_calibration_bins), 6
        ),
        "confusion": {
            "true_positive": int(tp),
            "false_positive": int(fp),
            "false_negative": int(fn),
            "true_negative": int(tn),
        },
        "precision": round(safe_div(tp, tp + fp), 6),
        "recall": round(safe_div(tp, tp + fn), 6),
        "f1": round(
            safe_div(2 * tp, 2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0, 6
        ),
        "accuracy": round(safe_div(tp + tn, n), 6),
        "precision_at_k": {},
        "recall_at_k": {},
        "lift_at_k": {},
        "calibration": calibration_table(true_arr, score_arr, n_calibration_bins),
    }

    for k in ks:
        k = int(max(1, min(int(k), n)))
        report["precision_at_k"][str(k)] = round(
            precision_at_k(true_arr, score_arr, k), 6
        )
        report["recall_at_k"][str(k)] = round(
            recall_at_k(true_arr, score_arr, k), 6
        )
        report["lift_at_k"][str(k)] = round(
            lift_at_k(true_arr, score_arr, k), 6
        )

    # Precision at the top 1% — the realistic "one screen of results" depth.
    top_pct = max(1, int(round(n * 0.01)))
    report["precision_at_1pct"] = round(
        precision_at_k(true_arr, score_arr, top_pct), 6
    )
    report["recall_at_1pct"] = round(
        recall_at_k(true_arr, score_arr, top_pct), 6
    )
    return report


# ---------------------------------------------------------------------------
# Operating threshold
# ---------------------------------------------------------------------------
#
# A confusion matrix at a fixed 0.5 cut-off describes a workflow nobody
# runs. Analysts do not review "everything above 0.5" — they review a
# fixed number of wallets a day, or they demand a minimum precision before
# an alert is worth their time. The functions below turn the ranking into
# the cut-off that corresponds to that workflow, so the threshold is
# derived from the data instead of assumed.


def _ranking_arrays(
    y_true: Sequence[int], y_score: Sequence[float]
) -> "tuple[np.ndarray, np.ndarray]":
    """Convert inputs to float arrays without refusing an empty sample.

    Unlike :func:`_as_arrays` this does not raise on an empty sample: the
    threshold helpers must degrade gracefully (they report that no
    threshold could be derived) rather than blow up the training report.
    """
    true_arr = np.asarray(list(y_true), dtype=float).ravel()
    score_arr = np.asarray(list(y_score), dtype=float).ravel()
    if true_arr.shape[0] != score_arr.shape[0]:
        raise ValueError(
            f"y_true ({true_arr.shape[0]}) and y_score "
            f"({score_arr.shape[0]}) must have the same length"
        )
    score_arr = np.nan_to_num(score_arr, nan=0.0, posinf=1.0, neginf=0.0)
    true_arr = np.nan_to_num(true_arr, nan=0.0, posinf=1.0, neginf=0.0)
    return true_arr, score_arr


def _tie_groups(score_arr: np.ndarray) -> "tuple[np.ndarray, np.ndarray]":
    """Group a descending score vector into runs of equal scores.

    Returns ``(sorted_scores, group_ends)`` where ``group_ends[i]`` is the
    index of the last member of the i-th tie group. Ties are handled as a
    group rather than by position: two wallets with the same score must
    either both be reviewed or both be ignored, otherwise the reported
    flag count depends on the arbitrary order of the input rows.
    """
    order = np.argsort(-score_arr, kind="stable")
    sorted_scores = score_arr[order]
    if sorted_scores.size == 0:
        return sorted_scores, np.asarray([], dtype=int)
    group_ends = np.flatnonzero(np.append(sorted_scores[1:] != sorted_scores[:-1], True))
    return sorted_scores, group_ends


def threshold_for_capacity(
    y_true: Sequence[int], y_score: Sequence[float], capacity: int
) -> Dict[str, Any]:
    """Score cut-off implied by a fixed analyst review capacity.

    An analyst who can only look at ``capacity`` wallets a day is not
    making a "score >= t" decision — they are making a "which ``capacity``
    wallets do I look at" decision. This function reports the score of the
    last wallet in that top-``capacity`` set, which is the smallest cut-off
    that reproduces the workload. Anything at or above it would be
    reviewed, so the flagged count can exceed the capacity when scores tie
    at the threshold.

    Args:
        y_true: Binary labels (1 = confirmed-risk, 0 = benign).
        y_score: Predicted scores, higher = riskier.
        capacity: Number of wallets the analyst can review.

    Returns:
        A dict with the (clipped) ``capacity``, the ``threshold`` score,
        the number of samples ``n_flagged`` that the threshold actually
        selects, the ``expected_precision`` and ``expected_recall`` of
        that set, and the population ``base_rate``.

        A sample with no positives — or an empty sample — has no
        defensible cut-off, so the function returns ``threshold``,
        ``expected_precision`` and ``expected_recall`` as ``None`` together
        with a ``note`` explaining why, instead of raising.
    """
    true_arr, score_arr = _ranking_arrays(y_true, y_score)
    n = int(true_arr.shape[0])

    if n == 0:
        return {
            "capacity": 0,
            "threshold": None,
            "n_flagged": 0,
            "expected_precision": None,
            "expected_recall": None,
            "base_rate": None,
            "note": (
                "No samples: an operating threshold cannot be derived from "
                "an empty evaluation."
            ),
        }

    capacity = int(capacity)
    # Clipping mirrors precision@k: asking for more wallets than exist
    # means "review everything", not "review more than everything".
    k = int(max(1, min(capacity, n)))
    positives = float(true_arr.sum())
    base_rate = safe_div(positives, float(n))

    if positives <= 0:
        return {
            "capacity": k,
            "threshold": None,
            "n_flagged": 0,
            "expected_precision": None,
            "expected_recall": None,
            "base_rate": 0.0,
            "note": (
                "No positive samples: without a confirmed-risk wallet in "
                "the sample there is nothing to be precise or sensitive "
                "about, so no threshold can be derived."
            ),
        }

    sorted_scores, group_ends = _tie_groups(score_arr)
    threshold = float(sorted_scores[k - 1])
    group = int(np.searchsorted(group_ends, k - 1))
    n_flagged = int(group_ends[group]) + 1

    flagged = score_arr >= threshold
    true_positives = float(true_arr[flagged].sum())

    return {
        "capacity": k,
        "threshold": threshold,
        "n_flagged": n_flagged,
        "expected_precision": round(
            safe_div(true_positives, float(n_flagged)), 6
        ),
        "expected_recall": round(safe_div(true_positives, positives), 6),
        "base_rate": round(base_rate, 6),
    }


def select_threshold(
    y_true: Sequence[int],
    y_score: Sequence[float],
    target_recall: Optional[float] = None,
    target_precision: Optional[float] = None,
) -> Dict[str, Any]:
    """Smallest alert set that still meets the analyst's target.

    Given a minimum recall (and optionally a minimum precision), this
    returns the operating cut-off. Candidate thresholds are the distinct
    observed scores, and they are walked from the most specific (highest)
    down: the first candidate that meets the target(s) is chosen. That is
    the *tightest* threshold that still satisfies the requirement, which
    is what an analyst wants — walking the other way would let a single
    irrelevant high-scoring negative drag the cut-off down and flood the
    queue for no gain in recall.

    If no candidate can meet the target the function says so
    (``status == "unachievable"``) and reports the best values that were
    achievable, rather than quietly returning a threshold that misses the
    target.

    Args:
        y_true: Binary labels (1 = confirmed-risk, 0 = benign).
        y_score: Predicted scores, higher = riskier.
        target_recall: Minimum fraction of positives that must be caught.
        target_precision: Minimum fraction of alerts that must be true.

    Returns:
        A dict with ``status`` (``"ok"`` or ``"unachievable"``), the
        ``threshold``, the ``n_flagged``, the achieved ``precision`` and
        ``recall``, the ``base_rate`` and the targets that were asked for.
    """
    if target_recall is None and target_precision is None:
        raise ValueError(
            "select_threshold needs at least one of target_recall / "
            "target_precision"
        )

    true_arr, score_arr = _ranking_arrays(y_true, y_score)
    n = int(true_arr.shape[0])
    positives = float(true_arr.sum())
    base_rate = safe_div(positives, float(n))

    def _empty(status: str, note: str) -> Dict[str, Any]:
        return {
            "status": status,
            "threshold": None,
            "n_flagged": 0,
            "precision": None,
            "recall": None,
            "base_rate": round(base_rate, 6) if n else None,
            "target_recall": target_recall,
            "target_precision": target_precision,
            "note": note,
        }

    if n == 0:
        return _empty(
            "unachievable",
            "No samples: there is no ranking to threshold.",
        )
    if positives <= 0:
        return _empty(
            "unachievable",
            "No positive samples: recall and precision are undefined, so no "
            "threshold can be derived.",
        )

    order = np.argsort(-score_arr, kind="stable")
    sorted_scores = score_arr[order]
    sorted_truth = true_arr[order]
    group_ends = np.flatnonzero(np.append(sorted_scores[1:] != sorted_scores[:-1], True))
    cumulative_tp = np.cumsum(sorted_truth)

    candidates = sorted_scores[group_ends]
    n_flagged = (group_ends + 1).astype(float)
    true_positives = cumulative_tp[group_ends]
    precision = true_positives / n_flagged
    recall = true_positives / positives

    tolerance = 1e-12
    chosen = None
    for index in range(candidates.shape[0]):
        recall_ok = target_recall is None or recall[index] >= target_recall - tolerance
        precision_ok = (
            target_precision is None
            or precision[index] >= target_precision - tolerance
        )
        if recall_ok and precision_ok:
            chosen = index
            break

    if chosen is None:
        # Report the closest achievable behaviour instead of a threshold
        # that misses the target: the candidate with the highest recall,
        # broken by precision, and the best precision available at all.
        best_recall_index = int(np.argmax(recall))
        best_precision_index = int(np.argmax(precision))
        return {
            "status": "unachievable",
            "threshold": float(candidates[best_recall_index]),
            "n_flagged": int(n_flagged[best_recall_index]),
            "precision": round(float(precision[best_recall_index]), 6),
            "recall": round(float(recall[best_recall_index]), 6),
            "base_rate": round(base_rate, 6),
            "target_recall": target_recall,
            "target_precision": target_precision,
            "best_achievable": {
                "max_recall": round(float(recall.max()), 6),
                "max_precision": round(float(precision.max()), 6),
                "best_precision_threshold": float(candidates[best_precision_index]),
                "best_precision_n_flagged": int(n_flagged[best_precision_index]),
                "threshold": float(candidates[best_recall_index]),
                "n_flagged": int(n_flagged[best_recall_index]),
                "precision": round(float(precision[best_recall_index]), 6),
                "recall": round(float(recall[best_recall_index]), 6),
            },
            "note": (
                "No score cut-off meets the requested target on this "
                "sample; the reported values are the best that were "
                "achievable."
            ),
        }

    return {
        "status": "ok",
        "threshold": float(candidates[chosen]),
        "n_flagged": int(n_flagged[chosen]),
        "precision": round(float(precision[chosen]), 6),
        "recall": round(float(recall[chosen]), 6),
        "base_rate": round(base_rate, 6),
        "target_recall": target_recall,
        "target_precision": target_precision,
    }


def recommend_thresholds(
    y_true: Sequence[int],
    y_score: Sequence[float],
    capacities: Sequence[int] = (10, 25, 50, 100),
) -> Dict[str, Any]:
    """Operating thresholds for a set of analyst review capacities.

    This is the report an analyst actually acts on: for each number of
    wallets they can review per day, what score cut-off should the
    alerting pipeline use, and what precision and recall should they
    expect from it?

    Args:
        y_true: Binary labels (1 = confirmed-risk, 0 = benign).
        y_score: Predicted scores, higher = riskier.
        capacities: Review capacities to report thresholds for.

    Returns:
        A dict with the population ``base_rate``, the ``n_samples``, the
        ``n_positive`` and a ``thresholds`` list holding one
        :func:`threshold_for_capacity` entry per requested capacity.
    """
    true_arr, score_arr = _ranking_arrays(y_true, y_score)
    n = int(true_arr.shape[0])
    positives = int(true_arr.sum())

    entries: List[Dict[str, Any]] = []
    for capacity in capacities:
        entries.append(
            threshold_for_capacity(true_arr.tolist(), score_arr.tolist(), capacity)
        )

    return {
        "base_rate": round(safe_div(float(positives), float(n)), 6) if n else None,
        "n_samples": n,
        "n_positive": positives,
        "thresholds": entries,
    }
