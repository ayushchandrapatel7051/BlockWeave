"""Ablation of the engine's machine-learning signal sources.

The engine combines two learned signals — a supervised risk model fitted
to the weak label, and an unsupervised anomaly detector that never sees a
label — on top of deterministic intelligence (sanctions matches, mixer
hits). From the outside it is not obvious that both learned signals earn
their place. The supervised model inherits every weakness of the label
construct; the anomaly model is fitted to "what looks unusual", which is
not the same as "what is risky". A signal that carries no label
information is a source of noise dressed up as evidence, and the fusion
in :mod:`src.risk.scoring` gives both signals a vote.

This module measures the contribution of each source on a **held-out**
split: every model is trained on one part of the data and asked to rank
the other part, and the resulting rankings are compared side by side. The
split is deliberately random rather than temporal — the question here is
"does this signal carry risk information at all", not "would this signal
have generalised forward in time", and the temporal question is answered
by the causal evaluation in :mod:`src.risk.supervised`.

Three results are reported:

* each source's ranking quality on the held-out split (PR-AUC, and
  precision/recall at the review depths that matter operationally);
* whether the two sources are **redundant** — a high rank correlation
  means the second signal is telling the analyst nothing the first did
  not already say;
* whether an illustrative **blend** of the two beats the better source on
  its own. The blend here is a plain average of the two normalised
  scores; it is a diagnostic, not the production fusion rule, which lives
  in :mod:`src.risk.scoring` and is deliberately not reproduced here.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from src.risk.evaluation import binary_classification_report
from src.risk.ml_scoring import MLAnomalyDetector
from src.risk.supervised import SupervisedRiskModel, TrainingSample

__all__ = [
    "compare_signal_sources",
    "signal_ablation",
]


def _ranker_metrics(
    y_true: Sequence[int],
    scores: Sequence[float],
    depths: Sequence[int] = (10, 25, 50),
) -> Dict[str, Any]:
    """Ranking metrics for one signal, at the given review depths."""
    report = binary_classification_report(y_true, scores)
    n = int(report.get("n_samples", 0))
    precision_at_k: Dict[str, Any] = {}
    recall_at_k: Dict[str, Any] = {}
    lift_at_k: Dict[str, Any] = {}
    for depth in depths:
        k = int(max(1, min(int(depth), n))) if n else 1
        key = str(k)
        precision_at_k[key] = report.get("precision_at_k", {}).get(key)
        recall_at_k[key] = report.get("recall_at_k", {}).get(key)
        lift_at_k[key] = report.get("lift_at_k", {}).get(key)
    return {
        "n_samples": n,
        "n_positive": report.get("n_positive", 0),
        "pr_auc": report.get("pr_auc"),
        "roc_auc": report.get("roc_auc"),
        "precision_at_k": precision_at_k,
        "recall_at_k": recall_at_k,
        "lift_at_k": lift_at_k,
        "mean_score": round(float(np.mean(scores)), 6) if len(scores) else None,
    }


def _rank_correlation(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    """Spearman rank correlation between two score vectors."""
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    if x.size != y.size or x.size < 3:
        return None
    if np.all(x == x[0]) or np.all(y == y[0]):
        # A constant vector has no rank order to correlate.
        return None
    x_rank = np.argsort(np.argsort(x)).astype(float)
    y_rank = np.argsort(np.argsort(y)).astype(float)
    x_rank -= x_rank.mean()
    y_rank -= y_rank.mean()
    denominator = float(np.sqrt((x_rank**2).sum() * (y_rank**2).sum()))
    if denominator <= 0:
        return None
    return round(float((x_rank * y_rank).sum() / denominator), 6)


def _normalise(scores: Sequence[float]) -> np.ndarray:
    """Scale scores to [0, 1] by their own min/max.

    The two signals live on different scales (a calibrated probability
    versus an anomaly score), so blending them raw would silently let the
    wider one dominate.
    """
    array = np.asarray(scores, dtype=float)
    if array.size == 0:
        return array
    low = float(array.min())
    high = float(array.max())
    if high - low <= 1e-12:
        return np.zeros_like(array)
    return (array - low) / (high - low)


def signal_ablation(
    samples: Sequence[TrainingSample],
    test_size: float = 0.3,
    random_state: Optional[int] = None,
    depths: Sequence[int] = (10, 25, 50),
) -> Dict[str, Any]:
    """Compare the learned signals on a held-out split.

    Args:
        samples: Labelled samples.
        test_size: Fraction of the data held out for scoring.
        random_state: Seed for the split, so the comparison is
            reproducible.
        depths: Review depths at which precision/recall/lift are reported.

    Returns:
        A dict with one entry per signal plus the redundancy and blend
        diagnostics. When there is not enough data to hold anything out,
        the result says so instead of returning empty metrics.
    """
    rows = list(samples)
    labels = np.array([int(s.label) for s in rows], dtype=int)

    positives = int(labels.sum())
    negatives = int(labels.size - positives)
    if positives < 2 or negatives < 2:
        return {
            "status": "not_enough_samples",
            "message": (
                "A held-out comparison needs at least two samples of each "
                f"class; the dataset has {positives} positive and "
                f"{negatives} negative."
            ),
            "n_samples": len(rows),
            "signals": {},
        }

    from sklearn.model_selection import train_test_split

    indices = np.arange(len(rows))
    train_idx, test_idx = train_test_split(
        indices,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )

    train_samples = [rows[i] for i in train_idx]
    test_samples = [rows[i] for i in test_idx]
    y_true = [int(s.label) for s in test_samples]

    # -- supervised signal --------------------------------------------------
    supervised_scores: List[float] = []
    supervised_ok = False
    try:
        model = SupervisedRiskModel(auto_load=False)
        model.train(train_samples, save=False, random_state=random_state)
        for sample in test_samples:
            prediction = model.predict(sample.features, explain=False)
            supervised_scores.append(float(prediction.risk_probability))
        supervised_ok = True
    except Exception as exc:  # pragma: no cover - defensive
        supervised_ok = False
        supervised_error = str(exc)

    # -- unsupervised signal ------------------------------------------------
    anomaly_scores: List[float] = []
    anomaly_ok = False
    try:
        detector = MLAnomalyDetector(auto_load=False)
        detector.train(
            [s.features for s in train_samples], save=False
        )
        for sample in test_samples:
            prediction = detector.predict_risk(
                wallet_address=sample.wallet_address,
                chain=sample.chain,
                features=sample.features,
            )
            anomaly_scores.append(float(prediction.anomaly_score))
        anomaly_ok = True
    except Exception as exc:  # pragma: no cover - defensive
        anomaly_ok = False
        anomaly_error = str(exc)

    signals: Dict[str, Any] = {}
    if supervised_ok:
        signals["supervised"] = _ranker_metrics(
            y_true, supervised_scores, depths=depths
        )
    if anomaly_ok:
        signals["anomaly"] = _ranker_metrics(y_true, anomaly_scores, depths=depths)

    result: Dict[str, Any] = {
        "status": "ok" if signals else "failed",
        "split": "held_out_random",
        "n_train": len(train_samples),
        "n_test": len(test_samples),
        "n_positive_test": int(sum(y_true)),
        "signals": signals,
    }

    if not supervised_ok and not anomaly_ok:
        result["message"] = (
            "Neither signal could be trained on the held-out split: "
            f"{supervised_error if supervised_ok is False else ''} "
            f"{anomaly_error if anomaly_ok is False else ''}".strip()
        )
        return result

    if supervised_ok and anomaly_ok:
        correlation = _rank_correlation(supervised_scores, anomaly_scores)
        result["redundancy"] = {
            "rank_correlation": correlation,
            "note": (
                "A high rank correlation means the two signals rank wallets "
                "almost identically, so the unsupervised detector adds "
                "little to the supervised one at serving time."
                if correlation is not None
                else "The rank correlation could not be computed (one of the "
                "score vectors is constant)."
            ),
        }

        blend = _normalise(supervised_scores) + _normalise(anomaly_scores)
        result["blend"] = _ranker_metrics(y_true, list(blend), depths=depths)
        result["blend"]["note"] = (
            "An illustrative average of the two min-max normalised scores. "
            "It is a diagnostic of whether the signals are complementary; "
            "the production fusion rule is in src.risk/scoring.py."
        )

    return result


def compare_signal_sources(
    samples: Sequence[TrainingSample],
    test_size: float = 0.3,
    random_state: Optional[int] = None,
) -> Dict[str, Any]:
    """Alias for :func:`signal_ablation`, kept for readability at call sites."""
    return signal_ablation(
        samples, test_size=test_size, random_state=random_state
    )
