"""Model-family comparison — evidence that the chosen model family is right.

The engine serves one supervised model family: a histogram gradient booster
(:class:`~src.risk.supervised.SupervisedRiskModel`). That choice was made on
intuition, not on measurement, and intuition is exactly the thing a reviewer
asks about: *"why a booster and not a linear model, a bagged forest, or
something simpler that we could explain to an analyst in one sentence?"*

This module answers that question the only defensible way: by **measuring**
the alternatives on the same data, under the same protocol, and reporting the
result next to the incumbent.

Two properties make the comparison meaningful rather than decorative.

**Same protocol for everybody.** Every candidate is scored on the *same*
samples with the *same* folds. The headline number is the **causal temporal**
out-of-fold PR-AUC produced by
:func:`~src.risk.supervised.causal_temporal_evaluate`: the training set of a
fold contains only wallets strictly older than the wallets being scored, so
the number answers "how would this model have behaved on wallets it had not
seen yet?". A stratified random split is reported alongside it purely as an
optimistic reference — it lets behaviourally near-identical wallets sit on
both sides of the split and therefore flatters every model.

**Coverage is reported, so an easier-to-evaluate model cannot win by
default.** The causal protocol is strict: a block that is too thin to carry
at least five samples of each class is *skipped*, not scored. Two candidates
can therefore end up with different numbers of scored samples, and a PR-AUC
computed on 40 wallets is not comparable with one computed on 400. The
comparison therefore reports ``coverage`` and ``n_samples_scored`` next to
every metric, and the recommendation is qualified rather than absolute.

The comparison is deliberately *not* a benchmark. It is one dataset, with
weak labels derived from sanctions lists, harvested at one moment in time. A
candidate that wins here has earned the right to be argued about, not the
right to be deployed. The module says so in its ``note``.

Everything here is read-only with respect to the rest of the engine: no
artifact is written and no existing module is modified.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

import numpy as np

from src.risk.supervised import (
    SUPERVISED_FEATURES,
    SupervisedRiskModel,
    TrainingSample,
    causal_temporal_evaluate,
    random_split_evaluate,
)
from src.utils.config import settings

__all__ = [
    "CANDIDATE_FAMILIES",
    "SIMPLICITY_ORDER",
    "PipelineRiskModel",
    "compare_model_families",
    "default_candidate_factories",
]

# ---------------------------------------------------------------------------
# Candidate model families
# ---------------------------------------------------------------------------

#: The families compared by default, and the names under which they are
#: reported. ``hist_gradient_boosting`` is the incumbent: it is what
#: :class:`~src.risk.supervised.SupervisedRiskModel` serves today.
CANDIDATE_FAMILIES: Tuple[str, ...] = (
    "logistic_regression",
    "random_forest",
    "hist_gradient_boosting",
    "extra_trees",
)

#: Tie-break order, cheapest-and-simplest first. When two candidates reach
#: the same causal PR-AUC, the one that is faster to train, faster to serve
#: and easier to explain wins — a tie is not a reason to keep the more
#: complicated model.
SIMPLICITY_ORDER: Tuple[str, ...] = (
    "logistic_regression",
    "extra_trees",
    "random_forest",
    "hist_gradient_boosting",
)

#: Minimum number of samples of each class in a scored causal test block.
#: Mirrors the default of :func:`~src.risk.supervised.causal_temporal_evaluate`
#: and exists so the comparison cannot quote a PR-AUC computed on a window
#: that three positives and one negative happen to support.
MIN_TEST_PER_CLASS = 5

#: Minimum number of samples of each class in a causal training set.
MIN_TRAIN_PER_CLASS = 3


def default_candidate_factories(
    random_state: Optional[int] = None,
) -> Dict[str, Callable[[], Any]]:
    """Build one scikit-learn pipeline factory per candidate family.

    Each factory returns a **fresh, unfitted** pipeline. The pipelines are
    deliberately simple: the question is which *family* generalises, not
    which hyper-parameter setting wins. The one thing every family shares is
    the treatment of the feature vector — the raw numeric
    :data:`~src.risk.supervised.SUPERVISED_FEATURES` values of the sample,
    with missing structural graph features left as ``NaN`` by the shared
    matrix builder and imputed once, identically, for every candidate.

    Args:
        random_state: Seed for the stochastic learners. ``None`` uses the
            application's ``ML_RANDOM_STATE``.

    Returns:
        A mapping of family name to a zero-argument factory.
    """
    from sklearn.ensemble import (
        ExtraTreesClassifier,
        HistGradientBoostingClassifier,
        RandomForestClassifier,
    )
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    seed = settings.ML_RANDOM_STATE if random_state is None else int(random_state)

    return {
        # A linear baseline: the most explainable family there is, and the
        # one that shows whether the problem needs interactions at all.
        "logistic_regression": lambda: Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "model",
                    LogisticRegression(max_iter=2000, class_weight="balanced"),
                ),
            ]
        ),
        # Bagged trees: lower variance than a single tree, but high bias.
        "random_forest": lambda: Pipeline(
            [
                (
                    "model",
                    RandomForestClassifier(
                        n_estimators=300,
                        class_weight="balanced_subsample",
                        random_state=seed,
                        n_jobs=-1,
                    ),
                )
            ]
        ),
        # The incumbent.
        "hist_gradient_boosting": lambda: Pipeline(
            [
                (
                    "model",
                    HistGradientBoostingClassifier(random_state=seed),
                )
            ]
        ),
        # Extremely randomised trees: cheaper and lower-variance than a
        # forest, but with weaker splits.
        "extra_trees": lambda: Pipeline(
            [
                (
                    "model",
                    ExtraTreesClassifier(
                        n_estimators=300,
                        class_weight="balanced",
                        random_state=seed,
                        n_jobs=-1,
                    ),
                )
            ]
        ),
    }


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------


def _column_medians(matrix: np.ndarray) -> np.ndarray:
    """Per-column median of the training matrix, ignoring missing values.

    A column that is entirely missing in the training set has no median; it
    falls back to ``0.0``. The value is irrelevant as long as it is the same
    for every candidate — it marks "not measured" as a constant, which the
    ``graph_available`` flag already carries separately.
    """
    medians = np.zeros(matrix.shape[1], dtype=float)
    for index in range(matrix.shape[1]):
        column = matrix[:, index]
        finite = column[np.isfinite(column)]
        if finite.size:
            medians[index] = float(np.median(finite))
    return medians


def _impute(matrix: np.ndarray, medians: np.ndarray) -> np.ndarray:
    """Replace missing values with the training-set median of their column."""
    filled = np.array(matrix, dtype=float, copy=True)
    if filled.size == 0:
        return filled
    missing = ~np.isfinite(filled)
    if missing.any():
        columns = np.where(missing)[1]
        filled[missing] = medians[columns]
    return filled


class PipelineRiskModel:
    """Adapts a scikit-learn pipeline to the interface the evaluators expect.

    :func:`~src.risk.supervised.causal_temporal_evaluate` and
    :func:`~src.risk.supervised.random_split_evaluate` were written against
    :class:`~src.risk.supervised.SupervisedRiskModel` and call three methods
    on whatever ``model_factory`` returns: ``train``, ``build_matrix`` and
    ``_predict_proba``. Rather than re-implement the causal protocol here —
    and risk quietly weakening its guarantees — this adapter exposes the same
    three methods over an arbitrary scikit-learn pipeline, so the *existing*
    strict temporal evaluator can score every candidate on equal terms.

    The probabilities are calibrated (sigmoid) when the training set is large
    enough for the calibration folds to be meaningful; otherwise the raw
    pipeline is used. Calibration is applied identically to every candidate,
    because a Brier score and an expected calibration error are only
    comparable between models whose probabilities mean the same thing.
    """

    def __init__(
        self,
        factory: Callable[[], Any],
        random_state: Optional[int] = None,
    ) -> None:
        self.factory = factory
        self.random_state = random_state
        self._estimator: Any = None
        self._medians: Optional[np.ndarray] = None
        self._calibrated = False

    # -- feature assembly ---------------------------------------------------

    @staticmethod
    def build_matrix(rows: Sequence[Any]) -> np.ndarray:
        """Assemble the raw supervised feature matrix for a list of features.

        Uses the same builder as the served model, so every candidate sees
        exactly the values the incumbent sees — including ``NaN`` for
        structural graph features that were never measured.
        """
        if not rows:
            return np.zeros((0, len(SUPERVISED_FEATURES)), dtype=float)
        return np.array(
            [SupervisedRiskModel.build_vector(features) for features in rows],
            dtype=float,
        )

    # -- training -----------------------------------------------------------

    def train(
        self,
        samples: Sequence[TrainingSample],
        save: bool = True,
        random_state: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fit the underlying pipeline on the given samples.

        Args:
            samples: Labelled training samples.
            save: Ignored — this adapter never persists anything.
            random_state: Accepted for interface compatibility.

        Returns:
            A small metadata dict describing the fit.
        """
        features = [sample.features for sample in samples]
        labels = np.array([int(sample.label) for sample in samples], dtype=int)
        matrix = self.build_matrix(features)

        self._medians = _column_medians(matrix)
        filled = _impute(matrix, self._medians)

        estimator = self.factory()
        self._estimator, self._calibrated = _fit_calibrated(estimator, filled, labels)

        return {
            "n_samples": int(matrix.shape[0]),
            "n_features": int(matrix.shape[1]),
            "calibrated": self._calibrated,
            "saved": False,
        }

    # -- prediction ---------------------------------------------------------

    def _predict_proba(self, matrix: np.ndarray) -> np.ndarray:
        """Positive-class probability for a raw feature matrix."""
        array = np.asarray(matrix, dtype=float)
        if self._estimator is None or array.shape[0] == 0:
            return np.zeros(array.shape[0], dtype=float)
        medians = (
            self._medians
            if self._medians is not None
            else np.zeros(array.shape[1], dtype=float)
        )
        filled = _impute(array, medians)
        proba = self._estimator.predict_proba(filled)
        classes = list(getattr(self._estimator, "classes_", [0, 1]))
        if 1 in classes:
            return np.asarray(proba[:, classes.index(1)], dtype=float)
        return np.zeros(array.shape[0], dtype=float)


def _fit_calibrated(
    estimator: Any,
    matrix: np.ndarray,
    labels: np.ndarray,
) -> Tuple[Any, bool]:
    """Fit ``estimator``, preferring a sigmoid-calibrated version of it.

    Calibration needs enough samples per class for its internal folds; when
    there are not, the raw estimator is fitted instead. Both outcomes are
    legitimate, and the fallback is applied identically to every candidate.
    """
    try:
        from sklearn.calibration import CalibratedClassifierCV

        calibrated = CalibratedClassifierCV(
            estimator=estimator, method="sigmoid", cv=3
        )
        calibrated.fit(matrix, labels)
        return calibrated, True
    except Exception:  # pragma: no cover - depends on fold geometry
        estimator.fit(matrix, labels)
        return estimator, False


# ---------------------------------------------------------------------------
# Candidate evaluation
# ---------------------------------------------------------------------------


def _empty_candidate(name: str) -> Dict[str, Any]:
    """A candidate entry with every metric present and empty."""
    return {
        "family": name,
        "status": "not_evaluated",
        "error": None,
        "pr_auc": None,
        "roc_auc": None,
        "precision_at_k": {},
        "recall_at_k": {},
        "lift_at_k": {},
        "brier_score": None,
        "expected_calibration_error": None,
        "pr_auc_ci": {},
        "n_folds_scored": 0,
        "coverage": 0.0,
        "n_samples_scored": 0,
        "random_split": {},
        "temporal": {},
    }


def _evaluate_candidate(
    name: str,
    factory: Optional[Callable[[], Any]],
    samples: Sequence[TrainingSample],
    n_splits: int,
    random_state: Optional[int],
) -> Dict[str, Any]:
    """Score one candidate family under both protocols.

    A candidate that cannot be fitted is recorded as ``failed`` with the
    error message; it never aborts the comparison. One bad family is a fact
    about that family, not a reason to throw away the evidence about the
    others.
    """
    entry = _empty_candidate(name)

    if factory is None:
        entry["status"] = "failed"
        entry["error"] = f"unknown model family '{name}'"
        return entry

    def _model() -> PipelineRiskModel:
        return PipelineRiskModel(factory, random_state=random_state)

    # -- causal temporal protocol (the headline number) ----------------------
    try:
        temporal = causal_temporal_evaluate(
            samples,
            n_splits=n_splits,
            min_train_per_class=MIN_TRAIN_PER_CLASS,
            min_test_per_class=MIN_TEST_PER_CLASS,
            model_factory=_model,
            random_state=random_state,
        )
    except Exception as exc:
        entry["status"] = "failed"
        entry["error"] = f"{type(exc).__name__}: {exc}"
        return entry

    out_of_fold: Dict[str, Any] = temporal.get("out_of_fold") or {}
    entry["pr_auc"] = out_of_fold.get("pr_auc")
    entry["roc_auc"] = out_of_fold.get("roc_auc")
    entry["precision_at_k"] = out_of_fold.get("precision_at_k") or {}
    entry["recall_at_k"] = out_of_fold.get("recall_at_k") or {}
    entry["lift_at_k"] = out_of_fold.get("lift_at_k") or {}
    entry["brier_score"] = out_of_fold.get("brier_score")
    entry["expected_calibration_error"] = out_of_fold.get(
        "expected_calibration_error"
    )
    entry["pr_auc_ci"] = out_of_fold.get("pr_auc_ci") or {}
    entry["n_folds_scored"] = int(temporal.get("n_folds_scored") or 0)
    entry["coverage"] = float(temporal.get("coverage") or 0.0)
    entry["n_samples_scored"] = int(
        temporal.get("n_samples_scored_out_of_fold") or 0
    )
    entry["temporal"] = {
        "status": temporal.get("status"),
        "split_strategy": temporal.get("split_strategy"),
        "causality_enforced": temporal.get("causality_enforced"),
        "n_blocks": temporal.get("n_blocks"),
        "block_size": temporal.get("block_size"),
        "min_test_per_class": temporal.get("min_test_per_class"),
        "class_time_ranges": temporal.get("class_time_ranges") or {},
        "folds": temporal.get("folds") or [],
    }

    if entry["n_folds_scored"] == 0:
        entry["status"] = "no_causal_folds"
        entry["error"] = temporal.get("message")
        return entry

    # -- stratified random split (optimistic reference) ----------------------
    labels = np.array([int(sample.label) for sample in samples], dtype=int)
    minority = int(min(int(labels.sum()), int((labels == 0).sum())))
    random_splits = max(2, min(int(n_splits), minority))
    try:
        random_report = random_split_evaluate(
            samples,
            n_splits=random_splits,
            model_factory=_model,
            random_state=random_state,
        )
    except Exception as exc:  # pragma: no cover - defensive
        random_report = {
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
        }

    random_oof: Dict[str, Any] = random_report.get("out_of_fold") or {}
    entry["random_split"] = {
        "status": random_report.get("status", "ok"),
        "error": random_report.get("error"),
        "n_splits": random_report.get("n_splits"),
        "split_strategy": random_report.get("split_strategy"),
        "pr_auc": random_oof.get("pr_auc"),
        "roc_auc": random_oof.get("roc_auc"),
        "brier_score": random_oof.get("brier_score"),
        "expected_calibration_error": random_oof.get(
            "expected_calibration_error"
        ),
        "precision_at_k": random_oof.get("precision_at_k") or {},
        "recall_at_k": random_oof.get("recall_at_k") or {},
        "lift_at_k": random_oof.get("lift_at_k") or {},
        "pr_auc_ci": random_oof.get("pr_auc_ci") or {},
        "n_folds_scored": int(random_report.get("n_folds_scored") or 0),
        "coverage": float(random_report.get("coverage") or 0.0),
        "n_samples_scored": int(
            random_report.get("n_samples_scored_out_of_fold") or 0
        ),
    }

    entry["status"] = "ok"
    return entry


def _resolve_candidates(
    candidates: Any,
    random_state: Optional[int],
) -> Dict[str, Optional[Callable[[], Any]]]:
    """Normalise the ``candidates`` argument into name -> factory mapping.

    Accepts ``None`` (all default families), an iterable of family names, or
    a mapping of family name to a pipeline factory. Unknown names resolve to
    ``None`` and are reported as failed candidates rather than raising, so a
    typo in a report cannot take down a training run.
    """
    defaults = default_candidate_factories(random_state)

    if candidates is None:
        return dict(defaults)

    if isinstance(candidates, Mapping):
        resolved: Dict[str, Optional[Callable[[], Any]]] = {}
        for name, factory in candidates.items():
            key = str(name)
            if callable(factory):
                resolved[key] = factory
            else:
                resolved[key] = defaults.get(key)
        return resolved

    resolved = {}
    for name in candidates:
        key = str(name)
        resolved[key] = defaults.get(key)
    return resolved


def _recommend(
    results: Mapping[str, Dict[str, Any]],
) -> Tuple[Optional[str], str]:
    """Pick the candidate with the best causal PR-AUC.

    Ties are broken in favour of the simpler, faster model (see
    :data:`SIMPLICITY_ORDER`): a tie is an argument for the cheaper model,
    not for the more complicated one.
    """
    scored = [
        (name, entry)
        for name, entry in results.items()
        if entry.get("status") == "ok" and entry.get("pr_auc") is not None
    ]
    if not scored:
        return None, (
            "No candidate produced a causally valid out-of-fold score, so "
            "there is nothing to recommend. The dataset cannot support a "
            "strict temporal evaluation as it stands."
        )

    best = max(float(entry["pr_auc"]) for _, entry in scored)
    finalists = [
        name
        for name, entry in scored
        if best - float(entry["pr_auc"]) <= 1e-6
    ]

    def _rank(name: str) -> Tuple[int, str]:
        try:
            return SIMPLICITY_ORDER.index(name), name
        except ValueError:
            return len(SIMPLICITY_ORDER), name

    finalists.sort(key=_rank)
    chosen = finalists[0]

    reason = (
        f"'{chosen}' has the highest causal out-of-fold PR-AUC "
        f"({best:.3f})"
    )
    if len(finalists) > 1:
        reason += (
            ", tied with "
            + ", ".join(f"'{name}'" for name in finalists[1:])
            + f"; the tie was broken in favour of the simpler model."
        )
    coverages = {
        name: entry.get("coverage") for name, entry in scored
    }
    if len({value for value in coverages.values()}) > 1:
        reason += (
            ". The candidates did not all cover the same share of the "
            "dataset, so the comparison is not strictly like-for-like — "
            "check the coverage and the confidence interval before treating "
            "the ranking as decisive."
        )
    return chosen, reason


def _jsonable(value: Any) -> Any:
    """Convert numpy scalars and containers into plain JSON-safe Python."""
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    return value


_NOTE = (
    "What this comparison shows: every candidate family was trained on the "
    "same labelled samples and scored with the same two protocols. The "
    "headline PR-AUC is the causal temporal out-of-fold score — in every "
    "fold the training set contains only wallets first seen strictly before "
    "the wallets being scored, and thin blocks are skipped rather than "
    "scored. The stratified-random-split figures are an optimistic "
    "reference, not a result: a random split lets behaviourally similar "
    "wallets sit on both sides and flatters every model. "
    "What it does NOT show: this is one dataset harvested at one moment in "
    "time with weak, sanctions-derived labels, so it is a comparison, not a "
    "benchmark. A higher PR-AUC measured on a smaller covered sample is not "
    "automatically better — compare the coverage, the number of samples "
    "scored and the bootstrap interval before treating a difference as "
    "real. Differences smaller than the confidence intervals are not "
    "evidence at all. And a candidate that wins this comparison has earned "
    "the right to be argued about, not the right to replace the incumbent "
    "in production."
)


def compare_model_families(
    samples: Sequence[TrainingSample],
    candidates: Any = None,
    n_splits: int = 3,
    random_state: Optional[int] = None,
) -> Dict[str, Any]:
    """Compare model families on the same data under the same protocol.

    Args:
        samples: Labelled samples, each with an ``first_seen`` timestamp.
        candidates: Which families to compare. ``None`` compares all of
            :data:`CANDIDATE_FAMILIES`; an iterable of family names selects
            a subset; a mapping of name to pipeline factory allows a custom
            family to be included. Unknown names are reported as failed
            candidates rather than raising.
        n_splits: Number of chronological blocks used by the causal temporal
            protocol.
        random_state: Seed for the split and the stochastic learners.

    Returns:
        A JSON-serialisable dict with one entry per candidate, a
        ``recommendation`` naming the family with the best causal PR-AUC, and
        a ``note`` explaining what the comparison does and does not show.
        When the data cannot support a comparison at all (fewer than two
        samples of either class), the status is ``not_enough_samples`` and
        no metrics are produced.
    """
    rows = list(samples)
    labels = np.array([int(sample.label) for sample in rows], dtype=int)
    n_samples = int(labels.size)
    positives = int(labels.sum()) if n_samples else 0
    negatives = n_samples - positives

    if positives < 2 or negatives < 2:
        return _jsonable(
            {
                "status": "not_enough_samples",
                "message": (
                    "A model-family comparison needs at least two samples of "
                    f"each class; the dataset has {positives} positive and "
                    f"{negatives} negative."
                ),
                "n_samples": n_samples,
                "n_positive": positives,
                "n_negative": negatives,
                "n_splits": int(n_splits),
                "candidates": {},
                "recommendation": None,
                "recommendation_reason": (
                    "No family could be compared: there is not enough "
                    "labelled data to fit and score any of them."
                ),
                "note": _NOTE,
            }
        )

    factories = _resolve_candidates(candidates, random_state)
    results: Dict[str, Dict[str, Any]] = {}
    for name, factory in factories.items():
        results[name] = _evaluate_candidate(
            name, factory, rows, int(n_splits), random_state
        )

    recommendation, reason = _recommend(results)
    scored = [
        entry
        for entry in results.values()
        if entry.get("status") == "ok"
    ]

    return _jsonable(
        {
            "status": "ok" if scored else "failed",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "n_samples": n_samples,
            "n_positive": positives,
            "n_negative": negatives,
            "positive_rate": round(positives / n_samples, 6),
            "n_splits": int(n_splits),
            "protocol": {
                "headline": "causal_temporal_out_of_fold",
                "reference": "stratified_random_split",
                "min_test_per_class": MIN_TEST_PER_CLASS,
                "min_train_per_class": MIN_TRAIN_PER_CLASS,
                "features": list(SUPERVISED_FEATURES),
                "note": (
                    "Every candidate sees the same samples, the same folds "
                    "and the same preprocessing. No candidate is ever scored "
                    "on data it was trained on."
                ),
            },
            "candidates": results,
            "recommendation": recommendation,
            "recommendation_reason": reason,
            "note": _NOTE,
        }
    )
