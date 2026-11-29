"""Label-confound diagnostics for the weakly labelled risk dataset.

The dataset has no analyst ground truth, so the *label* is a construct:
"this address is in a sanctions registry" versus "this address has no
sanctions exposure". That is a proxy, and proxies leak. If the two classes
differ systematically in some measured property — because of how the
negatives were sampled, not because of anything to do with laundering — then
the model learns that property instead of the risk signal, and every
reported metric is inflated by it.

This module measures the leak instead of hoping it is absent. For every
feature it compares the two class-conditional distributions and reports a
separation statistic, so the training report states which features are
separating the classes and how strongly.

The statistic used is the two-sample Kolmogorov–Smirnov distance, the
supremum of the difference between the empirical CDFs. It is
distribution-free, needs no binning, and is bounded to [0, 1]:

* ``0.0`` — the classes look identical.
* ``1.0`` — the classes do not overlap at all.

KS measures the *maximum* separation, which is what matters for a classifier
that could key on a single extreme value. It does not describe the bulk of
the data, so it is paired here with a **common support** measure: the
fraction of each class that falls inside the other class's central range.
A feature can have a middling KS and still be worthless if neither class
sits inside the other; conversely a feature with modest KS and high common
support is a feature the two populations genuinely share.

A feature with a high KS distance between the classes is a *confound*: it
separates "sanctioned" from "not sanctioned" for a reason that has nothing
to do with the label's meaning. Features like that are excluded from the
model vector, and the exclusion is justified by measurement rather than by
intuition.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np

__all__ = [
    "CONFOUND_KS_THRESHOLD",
    "LOW_OVERLAP_THRESHOLD",
    "class_overlap_report",
    "class_profile_report",
    "common_support",
    "confound_verdict",
    "ks_statistic",
]


# A common support below this means the two classes barely share a central
# range: the populations look like they came from different worlds, which
# is the signature of a sampling artefact rather than a risk signal.
LOW_OVERLAP_THRESHOLD = 0.5


# A KS distance at or above this is treated as a confound: the two classes
# barely overlap, so the feature is close to a direct encoding of the label.
#
# The line is drawn at 0.6 rather than at some rounder number because that
# is where a class-conditional distribution stops describing the *same*
# population. In a case-control study a covariate whose distributions
# differ that much is an imbalance that has to be corrected, not a signal
# that has to be learned.
CONFOUND_KS_THRESHOLD = 0.6

# Bands used to describe a separation strength in the report.
_SEVERITY_BANDS = (
    (0.8, "extreme"),
    (0.6, "high"),
    (0.4, "moderate"),
    (0.2, "low"),
)


def ks_statistic(a: Sequence[float], b: Sequence[float]) -> float:
    """Two-sample Kolmogorov–Smirnov distance between two samples.

    Args:
        a: First sample of values.
        b: Second sample of values.

    Returns:
        The supremum difference of the empirical CDFs, in ``[0, 1]``. Zero
        when either sample is empty.
    """
    x = np.asarray([v for v in a], dtype=float)
    y = np.asarray([v for v in b], dtype=float)
    x = x[np.isfinite(x)]
    y = y[np.isfinite(y)]
    if x.size == 0 or y.size == 0:
        return 0.0
    x = np.sort(x)
    y = np.sort(y)
    grid = np.concatenate([x, y])
    cdf_x = np.searchsorted(x, grid, side="right") / x.size
    cdf_y = np.searchsorted(y, grid, side="right") / y.size
    return float(np.max(np.abs(cdf_x - cdf_y)))


def _severity(ks: float) -> str:
    for threshold, name in _SEVERITY_BANDS:
        if ks >= threshold:
            return name
    return "negligible"


def common_support(
    a: Sequence[float],
    b: Sequence[float],
    low_quantile: float = 25.0,
    high_quantile: float = 75.0,
) -> Dict[str, Any]:
    """How much the two samples occupy each other's central range.

    KS answers "can the two distributions be told apart at their worst
    point". This answers the complementary question: "do the two groups
    actually live in the same region of the feature space, or is one of
    them drawn from somewhere else entirely?".

    The reference range of one sample is its ``[low_quantile,
    high_quantile]`` interval — the middle half of that distribution — so
    a handful of extreme values cannot widen the range enough to swallow
    the other class.

    The raw containment fractions depend on how wide the band is: with the
    interquartile band, a class contained entirely inside the other's band
    still only scores 0.5 on the raw fraction. The headline ``overlap``
    therefore divides by the band's own width, so 1.0 means "the two
    populations share their central mass" and 0.0 means "they do not
    overlap at all", independent of the band choice.

    Args:
        a: First sample of values.
        b: Second sample of values.
        low_quantile: Lower edge of the reference range, in percent.
        high_quantile: Upper edge of the reference range, in percent.

    Returns:
        ``a_in_b`` is the fraction of ``a`` inside ``b``'s central range,
        ``b_in_a`` the fraction of ``b`` inside ``a``'s, and ``overlap``
        the smaller of the two, normalised by the band width — a single
        number in ``[0, 1]`` describing the shared region. Zero when
        either sample is empty.
    """
    x = np.asarray([v for v in a], dtype=float)
    y = np.asarray([v for v in b], dtype=float)
    x = x[np.isfinite(x)]
    y = y[np.isfinite(y)]
    if x.size == 0 or y.size == 0:
        return {
            "a_in_b": 0.0,
            "b_in_a": 0.0,
            "overlap": 0.0,
            "a_range": None,
            "b_range": None,
        }

    x_lo, x_hi = np.percentile(x, [low_quantile, high_quantile])
    y_lo, y_hi = np.percentile(y, [low_quantile, high_quantile])

    a_in_b = float(np.mean((x >= y_lo) & (x <= y_hi)))
    b_in_a = float(np.mean((y >= x_lo) & (y <= x_hi)))

    band = max((float(high_quantile) - float(low_quantile)) / 100.0, 1e-9)
    overlap = min(a_in_b, b_in_a) / band

    return {
        "a_in_b": round(a_in_b, 6),
        "b_in_a": round(b_in_a, 6),
        "overlap": round(min(overlap, 1.0), 6),
        "a_range": [round(float(x_lo), 6), round(float(x_hi), 6)],
        "b_range": [round(float(y_lo), 6), round(float(y_hi), 6)],
    }


def _distribution(values: Sequence[float]) -> Dict[str, Any]:
    """Summary of one class-conditional distribution."""
    array = np.asarray([v for v in values], dtype=float)
    array = array[np.isfinite(array)]
    if array.size == 0:
        return {"n": 0, "median": None, "q25": None, "q75": None, "min": None, "max": None}
    return {
        "n": int(array.size),
        "median": round(float(np.median(array)), 6),
        "q25": round(float(np.percentile(array, 25)), 6),
        "q75": round(float(np.percentile(array, 75)), 6),
        "min": round(float(array.min()), 6),
        "max": round(float(array.max()), 6),
    }


def class_profile_report(
    samples: Iterable[Any],
    feature_names: Optional[Sequence[str]] = None,
    confound_threshold: float = CONFOUND_KS_THRESHOLD,
) -> Dict[str, Any]:
    """Compare the class-conditional feature distributions.

    Args:
        samples: Iterable of objects exposing ``label`` and a ``features``
            attribute (a mapping or an object with named attributes).
        feature_names: Features to inspect. Defaults to every numeric feature
            found on the samples.
        confound_threshold: KS distance at or above which a feature is
            flagged as a confound.

    Returns:
        A report with per-feature distributions, separation statistics and
        the list of confounded features.
    """
    rows = list(samples)
    if not rows:
        return {"n_positive": 0, "n_negative": 0, "features": [], "confounded_features": []}

    names = list(feature_names) if feature_names is not None else None
    if names is None:
        names = _discover_feature_names(rows)

    per_feature: List[Dict[str, Any]] = []
    confounded: List[str] = []
    low_overlap: List[str] = []

    for name in names:
        positives: List[float] = []
        negatives: List[float] = []
        for sample in rows:
            value = _feature_value(sample, name)
            if value is None:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(number):
                continue
            if int(sample.label) == 1:
                positives.append(number)
            else:
                negatives.append(number)

        if not positives or not negatives:
            continue

        ks = ks_statistic(positives, negatives)
        severity = _severity(ks)
        is_confound = ks >= confound_threshold
        if is_confound:
            confounded.append(name)
        support = common_support(positives, negatives)
        if support["overlap"] < LOW_OVERLAP_THRESHOLD:
            low_overlap.append(name)
        per_feature.append(
            {
                "feature": name,
                "positive": _distribution(positives),
                "negative": _distribution(negatives),
                "ks": round(ks, 6),
                "separation": severity,
                "confounded": is_confound,
                "overlap": support,
            }
        )

    per_feature.sort(key=lambda row: row["ks"], reverse=True)

    n_positive = sum(1 for s in rows if int(s.label) == 1)
    return {
        "n_positive": n_positive,
        "n_negative": len(rows) - n_positive,
        "n_features_examined": len(per_feature),
        "features": per_feature,
        "confounded_features": confounded,
        "low_overlap_features": low_overlap,
        "confound_threshold": confound_threshold,
        "low_overlap_threshold": LOW_OVERLAP_THRESHOLD,
        "verdict": confound_verdict(
            confounded, n_positive, len(rows) - n_positive, low_overlap
        ),
    }


def class_overlap_report(
    samples: Iterable[Any],
    feature_names: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Report how much the two classes share each feature's central range.

    A feature can survive the KS test and still be a poor discriminator if
    the two populations barely occupy the same region of the feature space
    — that is the signature of a case-control imbalance. This report ranks
    the features by *lowest* common support, so the most separable ones
    surface first.

    Args:
        samples: Iterable of objects exposing ``label`` and ``features``.
        feature_names: Features to inspect. Defaults to every numeric
            feature found on the samples.

    Returns:
        ``{"features": [...], "low_overlap_features": [...]}`` where each
        row carries the feature name, the two directional containment
        fractions and the combined overlap.
    """
    profile = class_profile_report(samples, feature_names=feature_names)
    rows = [
        {
            "feature": row["feature"],
            "ks": row["ks"],
            "overlap": row["overlap"],
        }
        for row in profile.get("features", [])
    ]
    rows.sort(key=lambda row: row["overlap"]["overlap"])
    return {
        "n_positive": profile.get("n_positive", 0),
        "n_negative": profile.get("n_negative", 0),
        "features": rows,
        "low_overlap_features": list(profile.get("low_overlap_features", [])),
        "low_overlap_threshold": LOW_OVERLAP_THRESHOLD,
    }


def confound_verdict(
    confounded_features: Sequence[str],
    n_positive: int,
    n_negative: int,
    low_overlap_features: Optional[Sequence[str]] = None,
) -> str:
    """One-line summary of the confound situation."""
    if not confounded_features:
        message = (
            "No feature separates the two classes strongly enough to be "
            "treated as a label confound."
        )
        if low_overlap_features:
            listed = ", ".join(f"`{name}`" for name in low_overlap_features)
            message += (
                f" {len(low_overlap_features)} feature(s) still show little "
                f"common support ({listed}), so they are weak evidence at "
                "best."
            )
        return message
    listed = ", ".join(f"`{name}`" for name in confounded_features)
    return (
        f"{len(confounded_features)} feature(s) separate the classes almost "
        f"perfectly ({listed}). With {n_positive} positive and {n_negative} "
        "negative samples the model can reach a high score by reading those "
        "features alone, which measures the sampling of the labels rather "
        "than any laundering behaviour. They are excluded from the model "
        "vector and the training report states the exclusion."
    )


def _discover_feature_names(rows: Sequence[Any]) -> List[str]:
    """Collect the numeric feature names available on the samples."""
    names: List[str] = []
    seen = set()
    for sample in rows[:5]:
        features = getattr(sample, "features", None)
        if features is None:
            continue
        if isinstance(features, dict):
            candidates = list(features.keys())
        else:
            candidates = list(vars(features).keys())
        for name in candidates:
            if name in seen or name in ("graph", "wallet_address", "chain"):
                continue
            seen.add(name)
            names.append(name)
    return names


def _feature_value(sample: Any, name: str) -> Any:
    """Read one feature from a sample, tolerating dict or attribute style."""
    features = getattr(sample, "features", None)
    if features is None:
        return None
    if isinstance(features, dict):
        return features.get(name)
    return getattr(features, name, None)
