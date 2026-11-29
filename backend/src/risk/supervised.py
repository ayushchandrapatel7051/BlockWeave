"""Supervised behavioral risk model.

The unsupervised anomaly model (:mod:`src.risk.ml_scoring`) answers "is this
wallet's behaviour unusual relative to the population?". That is useful, but
it is not a risk model: an unusual wallet may simply be a busy exchange, and
the model has no way to express "unusual *and* associated with confirmed
risk".

This module adds a supervised layer on top of the same feature engineering.
A gradient-boosted classifier is trained on **weak labels** — addresses known
to be sanctioned versus addresses with no sanctions exposure — and emits a
calibrated probability that a wallet exhibits confirmed-risk behaviour.

Leakage control
---------------
Labels in this dataset are derived from sanctions lists, so any feature that
encodes proximity to a sanctioned address would be a proxy for the label.
Those features (:data:`~src.risk.features.PROXIMITY_GRAPH_FEATURES`) are
therefore **excluded from the feature vector** and used only for reporting
and by the deterministic rule layer. The model sees:

* the behavioural features (volume, velocity, burstiness, pass-through, ...),
* the *structural* graph features (degree, concentration, reciprocity), which
  describe the shape of the neighbourhood without saying who is in it, and
* a ``graph_available`` indicator, so the model can learn to discount
  structural evidence when it is missing.

A second, subtler leak is closed as well: ``wallet_age_days`` is dropped
from the supervised vector (see :data:`LABEL_LEAKAGE_FEATURES`). The
positives have been listed for years and the negatives were sampled from
recent blocks, so age separates the classes by construction rather than by
behaviour. The unsupervised model keeps it — with no labels, there is
nothing to leak.

Missing structural features are represented as ``NaN`` and handled natively
by the histogram gradient booster — never as ``0``, which would make
"not measured" indistinguishable from "measured and zero".

Explainability
--------------
Without a SHAP dependency this module uses two complementary techniques:

* **Global** — permutation importance on a held-out split, reported with a
  standard error so that noise-level features can be discarded.
* **Local** — leave-one-feature-out (LOO) attribution: for each feature the
  model's probability is recomputed with that feature replaced by its
  training median. The resulting drop is the feature's contribution to this
  specific score. This is exact for the model under test (no surrogate), and
  directly answers "why is *this* wallet flagged?".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.risk.evaluation import (
    binary_classification_report,
    bootstrap_pr_auc_ci,
    safe_div,
)
from src.risk.features import (
    ETH_BEHAVIORAL_FEATURES,
    MODEL_FEATURES,
    STRUCTURAL_GRAPH_FEATURES,
    WalletFeatures,
)
from src.utils.config import settings
from src.utils.logger import logger

__all__ = [
    "LABEL_LEAKAGE_FEATURES",
    "SCORE_REFERENCE_POINTS",
    "SUPERVISED_FEATURES",
    "SupervisedPrediction",
    "SupervisedRiskModel",
    "TrainingSample",
    "random_split_evaluate",
    "causal_temporal_evaluate",
    "walk_forward_evaluate",
]

# ---------------------------------------------------------------------------
# Canonical supervised feature order.
#
# Behavioural features first (same order as the unsupervised model so the two
# are easy to compare), then structural graph features, then the availability
# flag. The proximity features are deliberately absent — see the module
# docstring.
# ---------------------------------------------------------------------------

# Features that are excluded from the supervised vector even though the
# unsupervised model uses them.
#
# ``wallet_age_days`` encodes the *label-generating process*, not behaviour:
# the positives are entities that have been listed on sanctions lists for
# years, while the negatives are sampled from the most recent blocks, so
# their age distribution is near-zero by construction. A model that can read
# age learns "old = risky" — a rule about the harvest, not about the
# wallet, and one that does not survive deployment. The feature is still
# computed and still reported; the model just does not see it.
LABEL_LEAKAGE_FEATURES = frozenset({"wallet_age_days"})

_BEHAVIOURAL_FEATURES: List[str] = [
    name for name in MODEL_FEATURES if name not in LABEL_LEAKAGE_FEATURES
]

SUPERVISED_FEATURES: List[str] = (
    _BEHAVIOURAL_FEATURES
    + list(ETH_BEHAVIORAL_FEATURES)
    + list(STRUCTURAL_GRAPH_FEATURES)
    + ["graph_available"]
)

# Probability at/above which a wallet is considered flagged for triage.
DEFAULT_FLAG_THRESHOLD = 0.5

# Number of evenly spaced quantiles stored alongside the model to describe
# the score distribution it was fitted on. The grid is what the drift
# monitor reconstructs its reference from in the serving path.
SCORE_REFERENCE_POINTS = 100


def _quantile_grid(values: np.ndarray, points: int) -> np.ndarray:
    """Evenly spaced quantiles of a sample."""
    array = np.asarray(values, dtype=float).ravel()
    array = array[np.isfinite(array)]
    if array.size == 0:
        return np.array([], dtype=float)
    count = max(2, int(points))
    return np.asarray(
        np.quantile(array, np.linspace(0.0, 1.0, count)), dtype=float
    )


@dataclass
class TrainingSample:
    """One labelled wallet.

    Attributes:
        wallet_address: Address (original casing).
        chain: Blockchain name.
        label: 1 for a confirmed-risk address, 0 for a benign address.
        first_seen: Timestamp of the wallet's *first* observed activity. This
            is the ordering key for the temporal (walk-forward) split: it
            places both label classes on one comparable time axis. Using the
            last activity instead would be misleading here, because ambient
            (benign) samples are drawn from recent blocks and would all
            cluster at the end of the timeline, leaving the early folds with
            no negative examples at all.
        last_seen: Timestamp of the wallet's most recent observed activity.
        features: The extracted feature record.
        label_source: Free-text provenance of the label, kept for audit.
    """

    wallet_address: str
    chain: str
    label: int
    first_seen: datetime
    features: WalletFeatures
    label_source: str = "unknown"
    last_seen: Optional[datetime] = None


@dataclass
class SupervisedPrediction:
    """A calibrated risk assessment for one wallet."""

    risk_probability: float = 0.0
    risk_score: float = 0.0
    is_flagged: bool = False
    model_available: bool = False
    sufficient_history: bool = False
    data_completeness: float = 0.0
    contributions: List[Dict[str, Any]] = field(default_factory=list)
    feature_values: Dict[str, Optional[float]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "risk_probability": round(self.risk_probability, 4),
            "risk_score": round(self.risk_score, 2),
            "is_flagged": self.is_flagged,
            "model_available": self.model_available,
            "sufficient_history": self.sufficient_history,
            "data_completeness": round(self.data_completeness, 3),
            "contributions": self.contributions,
            "feature_values": self.feature_values,
        }


class SupervisedRiskModel:
    """Trained, calibrated supervised risk model.

    The model is deliberately conservative: with no trained artifact it
    reports ``model_available=False`` and scores 0 rather than guessing.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        extractor=None,
        calibration_method: str = "sigmoid",
        min_class_count_for_calibration: int = 5,
        auto_load: bool = True,
    ) -> None:
        self.model_path = Path(model_path or settings.ML_SUPERVISED_MODEL_PATH)
        self.extractor = extractor
        self.calibration_method = calibration_method
        self.min_class_count_for_calibration = int(min_class_count_for_calibration)

        self._model = None               # fitted (possibly calibrated) estimator
        self._raw_model = None           # uncalibrated estimator
        self._feature_medians: Optional[np.ndarray] = None
        self._trained_at: Optional[str] = None
        self._n_training_samples: int = 0
        self._class_counts: Dict[str, int] = {}
        self._calibrated: bool = False
        # Quantile grid describing the score distribution the model was
        # fitted on. It travels with the artifact so that the serving path
        # can monitor the live population for drift — see
        # :mod:`src.risk.monitoring`.
        self._score_reference: Optional[np.ndarray] = None

        # Load a previously trained bundle, exactly like the anomaly
        # detector does. Without this the serving path would never see the
        # supervised model: it would construct the object, find it empty,
        # and quietly fall back to the deterministic score.
        if auto_load:
            self.load(silent=True)

    # -- properties ---------------------------------------------------------

    @property
    def is_ready(self) -> bool:
        return self._model is not None and self._feature_medians is not None

    @property
    def score_reference(self) -> Optional[np.ndarray]:
        """Quantile grid of the training score distribution.

        This is the reference the drift monitor compares the live score
        population against. It is ``None`` for a model trained before the
        reference was recorded, or for a bundle saved without one.
        """
        return self._score_reference

    @property
    def metadata(self) -> Dict[str, Any]:
        """Provenance of the loaded model.

        A score without provenance is not something an analyst can defend:
        "how old is this model, what was it trained on, and is it
        calibrated?" are the first three questions asked when a score is
        challenged. Everything needed to answer them is here.
        """
        return {
            "model_path": str(self.model_path),
            "trained_at": self._trained_at,
            "n_training_samples": self._n_training_samples,
            "class_counts": dict(self._class_counts),
            "calibrated": self._calibrated,
            "feature_names": list(SUPERVISED_FEATURES),
            "n_features": len(SUPERVISED_FEATURES),
            "has_score_reference": self._score_reference is not None,
        }

    # -- feature assembly ---------------------------------------------------

    @staticmethod
    def build_vector(features: WalletFeatures) -> List[float]:
        """Assemble the supervised feature vector for one wallet.

        Structural graph features that are unavailable become ``NaN`` (the
        pipeline imputes missing structural features with training medians).
        The ``graph_available`` flag records whether any structural evidence
        was actually present.
        """
        vector: List[float] = [
            float(getattr(features, name, 0.0)) for name in _BEHAVIOURAL_FEATURES
        ]
        for name in ETH_BEHAVIORAL_FEATURES:
            vector.append(float(getattr(features, name, 0.0)))

        graph = features.graph
        graph_present = graph is not None and graph.is_available()
        for name in STRUCTURAL_GRAPH_FEATURES:
            value = getattr(graph, name, None) if graph is not None else None
            vector.append(float("nan") if value is None else float(value))
        vector.append(1.0 if graph_present else 0.0)
        return vector

    def build_matrix(
        self, rows: Sequence[WalletFeatures]
    ) -> np.ndarray:
        matrix = np.array(
            [self.build_vector(wf) for wf in rows], dtype=float
        )
        return np.nan_to_num(matrix, nan=np.nan, posinf=np.nan, neginf=np.nan)

    # -- training -----------------------------------------------------------

    def train(
        self,
        samples: Sequence[TrainingSample],
        save: bool = True,
        test_size: float = 0.25,
        random_state: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fit the supervised model on labelled samples.

        Args:
            samples: Labelled training samples.
            save: Persist the fitted bundle when True.
            test_size: Fraction of the data held out for the internal
                validation report.
            random_state: Seed for the internal train/validation split.

        Returns:
            Training metadata including an in-sample validation report.
        """
        from sklearn.ensemble import (
            ExtraTreesClassifier,
            HistGradientBoostingClassifier,
            RandomForestClassifier,
            VotingClassifier,
        )
        from sklearn.impute import SimpleImputer
        from sklearn.model_selection import train_test_split
        from sklearn.pipeline import Pipeline

        if not samples:
            raise ValueError("Cannot train on an empty sample set")

        features = [s.features for s in samples]
        labels = np.array([int(s.label) for s in samples], dtype=int)
        X = self.build_matrix(features)

        n = X.shape[0]
        positives = int(labels.sum())
        negatives = n - positives
        self._class_counts = {"positive": positives, "negative": negatives}
        if positives < 2 or negatives < 2:
            raise ValueError(
                "Need at least 2 samples per class to train a supervised model "
                f"(got {positives} positive / {negatives} negative)"
            )

        # Medians for the leave-one-out ablation baseline. Columns that are
        # entirely missing (e.g. a graph feature nobody measured) fall back
        # to 0.0 — they are still distinguishable from a real measurement by
        # the ``graph_available`` flag.
        medians = np.zeros(X.shape[1], dtype=float)
        for idx in range(X.shape[1]):
            column = X[:, idx]
            finite = column[np.isfinite(column)]
            if finite.size:
                medians[idx] = float(np.median(finite))
        self._feature_medians = medians

        seed = settings.ML_RANDOM_STATE if random_state is None else random_state

        # An internal split gives us an honest (if optimistic) sanity report
        # and the data needed for permutation importance.
        if n >= 20 and test_size > 0:
            stratify = labels if min(positives, negatives) >= 2 else None
            X_tr, X_va, y_tr, y_va = train_test_split(
                X, labels, test_size=test_size, random_state=seed, stratify=stratify
            )
        else:
            X_tr, X_va, y_tr, y_va = X, X, labels, labels

        def fit_estimator(X_fit: np.ndarray, y_fit: np.ndarray):
            """Fit a regularized tree ensemble (RF + ExtraTrees + HistGBM) and calibrate it."""
            enough_for_early_stopping = X_fit.shape[0] >= 50
            n_trees = 80 if X_fit.shape[0] < 60 else 250
            min_leaf = max(2, min(5, X_fit.shape[0] // 40))

            rf = RandomForestClassifier(
                n_estimators=n_trees,
                max_depth=12,
                min_samples_leaf=min_leaf,
                class_weight="balanced_subsample",
                random_state=seed,
                n_jobs=-1,
            )
            et = ExtraTreesClassifier(
                n_estimators=n_trees,
                max_depth=14,
                min_samples_leaf=min_leaf,
                class_weight="balanced",
                random_state=seed,
                n_jobs=-1,
            )
            hgb = HistGradientBoostingClassifier(
                max_iter=200 if X_fit.shape[0] >= 60 else 80,
                learning_rate=0.05,
                max_leaf_nodes=15,
                min_samples_leaf=max(5, X_fit.shape[0] // 50),
                l2_regularization=2.0,
                class_weight="balanced",
                early_stopping=enough_for_early_stopping,
                validation_fraction=0.15,
                random_state=seed,
            )

            # Soft-voting ensemble weighted toward RF & ExtraTrees (which
            # outperformed standalone HistGBM on causal temporal PR-AUC).
            ensemble = VotingClassifier(
                estimators=[("rf", rf), ("et", et), ("hgb", hgb)],
                voting="soft",
                weights=[2, 2, 1],
            )
            raw = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                    ("ensemble", ensemble),
                ]
            )
            raw.fit(X_fit, y_fit)

            calibrated = False
            model: Any = raw
            fit_pos = int(np.sum(y_fit == 1))
            fit_neg = int(np.sum(y_fit == 0))
            if min(fit_pos, fit_neg) >= self.min_class_count_for_calibration:
                try:
                    from sklearn.calibration import CalibratedClassifierCV

                    cv_folds = 3 if min(fit_pos, fit_neg) >= 9 else 2
                    model = CalibratedClassifierCV(
                        estimator=raw, method=self.calibration_method, cv=cv_folds
                    )
                    model.fit(X_fit, y_fit)
                    calibrated = True
                except Exception as exc:  # pragma: no cover - defensive
                    logger.warning(f"Calibration failed, using raw model: {exc}")
                    model = raw
                    calibrated = False
            return raw, model, calibrated

        raw, model, calibrated = fit_estimator(X_tr, y_tr)
        self._raw_model = raw
        self._model = model
        self._calibrated = calibrated

        report = binary_classification_report(
            y_va, self._predict_proba(X_va), threshold=DEFAULT_FLAG_THRESHOLD
        )

        # The validation split exists to produce that report, not to hold
        # data back: the artifact that gets served and saved is refitted on
        # every sample, so the deployed model is not permanently a
        # 75 %-of-the-data model.
        final_raw, final_model, final_calibrated = fit_estimator(X, labels)
        self._raw_model = final_raw
        self._model = final_model
        self._calibrated = final_calibrated

        self._trained_at = datetime.now(timezone.utc).isoformat()
        self._n_training_samples = n

        # Reference distribution of the model's own scores, recorded so that
        # the serving path can notice the live population drifting away
        # from the one the model was fitted on. It is a quantile grid
        # rather than the raw training scores: the grid carries the shape
        # of the distribution, is small enough to live inside the model
        # bundle, and does not smuggle the training labels into the
        # serving process.
        self._score_reference = _quantile_grid(
            self._predict_proba(X), SCORE_REFERENCE_POINTS
        )

        meta: Dict[str, Any] = {
            "trained_at": self._trained_at,
            "n_training_samples": n,
            "n_positive": positives,
            "n_negative": negatives,
            "positive_rate": round(safe_div(positives, n), 6),
            "n_features": len(SUPERVISED_FEATURES),
            "feature_names": list(SUPERVISED_FEATURES),
            "calibrated": self._calibrated,
            "calibration_method": self.calibration_method if self._calibrated else None,
            "model_path": str(self.model_path),
            "validation_report": report,
            "saved": False,
        }

        if save:
            self.save()
            meta["saved"] = True

        logger.info(
            f"Trained supervised risk model on {n} samples "
            f"({positives} positive / {negatives} negative), "
            f"validation PR-AUC={report['pr_auc']:.3f}"
        )
        return meta

    # -- persistence --------------------------------------------------------

    def save(self) -> str:
        """Persist the fitted model bundle via joblib."""
        import joblib

        if self._model is None:
            raise RuntimeError("No trained model to save")

        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        bundle = {
            "version": 3,
            "model": self._model,
            "raw_model": self._raw_model,
            "feature_names": list(SUPERVISED_FEATURES),
            "feature_medians": self._feature_medians,
            "trained_at": self._trained_at,
            "n_training_samples": self._n_training_samples,
            "class_counts": self._class_counts,
            "calibrated": self._calibrated,
            "score_reference": self._score_reference,
        }
        joblib.dump(bundle, self.model_path)
        logger.info(f"Saved supervised risk model to {self.model_path}")
        return str(self.model_path)

    def load(self, silent: bool = False) -> bool:
        """Load a persisted bundle. Never raises; returns True on success."""
        import joblib

        if not self.model_path.exists():
            if not silent:
                logger.warning(f"No supervised risk model found at {self.model_path}")
            return False

        try:
            bundle = joblib.load(self.model_path)
            stored = bundle.get("feature_names")
            if stored != list(SUPERVISED_FEATURES):
                logger.error(
                    "Supervised model feature schema mismatch — refusing to "
                    "load. Retrain the model."
                )
                return False
            self._model = bundle["model"]
            self._raw_model = bundle.get("raw_model")
            self._feature_medians = bundle.get("feature_medians")
            self._trained_at = bundle.get("trained_at")
            self._n_training_samples = bundle.get("n_training_samples", 0)
            self._class_counts = bundle.get("class_counts", {})
            self._calibrated = bool(bundle.get("calibrated", False))
            # Bundles written before the reference distribution was
            # recorded are still perfectly usable models; they simply
            # cannot be monitored for drift. Loading must not fail on
            # them, so the reference is optional rather than required.
            reference = bundle.get("score_reference")
            self._score_reference = (
                None
                if reference is None
                else np.asarray(reference, dtype=float).ravel()
            )
            logger.info(
                f"Loaded supervised risk model from {self.model_path} "
                f"(trained {self._trained_at}, "
                f"{self._n_training_samples} samples)"
            )
            return True
        except Exception as exc:  # pragma: no cover - defensive
            logger.error(f"Failed to load supervised risk model: {exc}")
            self._model = None
            return False

    # -- prediction ---------------------------------------------------------

    def _predict_proba(self, matrix: np.ndarray) -> np.ndarray:
        """Positive-class probability for a raw feature matrix."""
        if self._model is None:
            return np.zeros(matrix.shape[0], dtype=float)
        proba = self._model.predict_proba(matrix)
        classes = list(getattr(self._model, "classes_", [0, 1]))
        if 1 in classes:
            return np.asarray(proba[:, classes.index(1)], dtype=float)
        return np.zeros(matrix.shape[0], dtype=float)

    def predict(
        self,
        features: WalletFeatures,
        threshold: float = DEFAULT_FLAG_THRESHOLD,
        explain: bool = True,
        top_k: int = 8,
    ) -> SupervisedPrediction:
        """Score one wallet and (optionally) explain the score."""
        vector = np.array([self.build_vector(features)], dtype=float)
        values = {
            name: (None if not np.isfinite(v) else float(v))
            for name, v in zip(SUPERVISED_FEATURES, vector[0])
        }

        if not self.is_ready:
            return SupervisedPrediction(
                model_available=False,
                sufficient_history=features.sufficient_history,
                data_completeness=features.data_completeness,
                feature_values=values,
            )

        probability = float(self._predict_proba(vector)[0])
        probability = float(min(1.0, max(0.0, probability)))

        contributions: List[Dict[str, Any]] = []
        if explain:
            contributions = self.explain(vector, top_k=top_k)

        return SupervisedPrediction(
            risk_probability=probability,
            risk_score=probability * 100.0,
            is_flagged=probability >= float(threshold),
            model_available=True,
            sufficient_history=features.sufficient_history,
            data_completeness=features.data_completeness,
            contributions=contributions,
            feature_values=values,
        )

    # -- explainability -----------------------------------------------------

    def explain(
        self,
        vector: np.ndarray,
        top_k: int = 8,
    ) -> List[Dict[str, Any]]:
        """Leave-one-feature-out attribution for a single feature vector.

        For each feature the model's probability is recomputed with that
        feature replaced by its training median (or by ``NaN`` when the
        feature was already missing). The resulting drop is the feature's
        contribution to the observed score.

        Returns:
            A list of ``{"feature", "value", "contribution", "direction"}``
            dicts sorted by absolute contribution, largest first.
        """
        if self._model is None or self._feature_medians is None:
            return []
        if vector.ndim == 1:
            vector = vector.reshape(1, -1)

        base = float(self._predict_proba(vector)[0])
        contributions: List[Dict[str, Any]] = []
        for idx, name in enumerate(SUPERVISED_FEATURES):
            original = float(vector[0, idx])
            replacement = float(self._feature_medians[idx])
            if not np.isfinite(original):
                continue  # already missing: nothing to attribute
            ablated = vector.copy()
            ablated[0, idx] = replacement
            prob = float(self._predict_proba(ablated)[0])
            delta = base - prob
            contributions.append(
                {
                    "feature": name,
                    "value": original,
                    "ablation_value": replacement,
                    "contribution": round(delta, 5),
                    "direction": "increases_risk" if delta > 0 else "decreases_risk",
                }
            )
        contributions.sort(key=lambda c: abs(c["contribution"]), reverse=True)
        return contributions[: max(1, int(top_k))]

    def permutation_importance(
        self,
        X: np.ndarray,
        y: np.ndarray,
        n_repeats: int = 10,
        random_state: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Global feature importance via permutation on a held-out set.

        Returns:
            A list of ``{"feature", "importance", "std"}`` dicts sorted by
            importance. A negative or near-zero importance means the feature
            contributed nothing beyond noise on this split.
        """
        from sklearn.inspection import permutation_importance

        if self._model is None:
            return []
        if X.shape[0] < 5:
            return []
        seed = settings.ML_RANDOM_STATE if random_state is None else random_state
        result = permutation_importance(
            self._model,
            X,
            y,
            n_repeats=n_repeats,
            random_state=seed,
            scoring="average_precision",
        )
        rows = [
            {
                "feature": name,
                "importance": round(float(result.importances_mean[idx]), 6),
                "std": round(float(result.importances_std[idx]), 6),
            }
            for idx, name in enumerate(SUPERVISED_FEATURES)
        ]
        rows.sort(key=lambda r: r["importance"], reverse=True)
        return rows


# ---------------------------------------------------------------------------
# Walk-forward evaluation
# ---------------------------------------------------------------------------


def walk_forward_evaluate(
    samples: Sequence[TrainingSample],
    n_splits: int = 3,
    min_train_per_class: int = 3,
    model_factory: Optional[Any] = None,
    random_state: Optional[int] = None,
) -> Dict[str, Any]:
    """Time-ordered ("walk-forward") evaluation of the supervised model.

    A random split leaks the future into the past: a wallet observed in 2025
    may be near-duplicate behaviour of one observed in 2024, and the model
    effectively memorises the population. Ordering the samples by the end of
    their observed history and training only on the past gives an honest
    estimate of how the model will behave on new addresses.

    Args:
        samples: Labelled samples, each with an ``first_seen`` timestamp.
        n_splits: Number of chronological folds.
        min_train_per_class: Minimum number of positives/negatives required
            in the training window of a fold for that fold to be scored.
        model_factory: Callable returning an unfitted
            :class:`SupervisedRiskModel`. Defaults to the class itself.
        random_state: Seed for the internal split inside each fold.

    Returns:
        A report with per-fold metrics and the aggregate out-of-fold metrics.
    """
    if not samples:
        raise ValueError("No samples to evaluate")

    ordered = sorted(samples, key=lambda s: s.first_seen)
    if len(ordered) < 10:
        return {
            "error": "not_enough_samples",
            "n_samples": len(ordered),
            "message": "Walk-forward evaluation needs at least 10 samples",
        }

    n_splits = int(max(2, min(n_splits, len(ordered) // 3 or 2)))
    fold_size = len(ordered) // n_splits
    factory = model_factory or (lambda: SupervisedRiskModel())

    fold_reports: List[Dict[str, Any]] = []
    oof_true: List[int] = []
    oof_score: List[float] = []

    for fold in range(n_splits):
        start = fold * fold_size
        end = len(ordered) if fold == n_splits - 1 else (fold + 1) * fold_size
        test_samples = ordered[start:end]
        train_samples = ordered[:start]

        if not train_samples or not test_samples:
            # Fold 0 has no history to train on. It is recorded as a skipped
            # fold rather than silently dropped, so the reported fold count
            # matches the number of folds that were run.
            fold_reports.append(
                {
                    "fold": fold,
                    "skipped": True,
                    "reason": (
                        "no_training_data"
                        if not train_samples
                        else "no_test_samples"
                    ),
                    "n_train": len(train_samples),
                    "n_test": len(test_samples),
                }
            )
            continue

        train_labels = [s.label for s in train_samples]
        if (
            sum(train_labels) < min_train_per_class
            or (len(train_labels) - sum(train_labels)) < min_train_per_class
        ):
            fold_reports.append(
                {
                    "fold": fold,
                    "skipped": True,
                    "reason": "insufficient_training_data",
                    "n_train": len(train_samples),
                    "n_test": len(test_samples),
                }
            )
            continue

        model = factory()
        model.train(train_samples, save=False, random_state=random_state)

        X_test = model.build_matrix([s.features for s in test_samples])
        scores = model._predict_proba(X_test)
        y_test = [s.label for s in test_samples]

        report = binary_classification_report(
            y_test, scores, threshold=DEFAULT_FLAG_THRESHOLD
        )
        report["fold"] = fold
        report["n_train"] = len(train_samples)
        report["n_test"] = len(test_samples)
        report["train_end"] = train_samples[-1].first_seen.isoformat()
        report["test_start"] = test_samples[0].first_seen.isoformat()
        report["test_end"] = test_samples[-1].first_seen.isoformat()
        fold_reports.append(report)

        oof_true.extend(y_test)
        oof_score.extend(float(s) for s in scores)

    aggregate: Dict[str, Any] = {}
    if oof_true:
        aggregate = binary_classification_report(
            oof_true, oof_score, threshold=DEFAULT_FLAG_THRESHOLD
        )
        aggregate["pr_auc_ci"] = bootstrap_pr_auc_ci(oof_true, oof_score)

    return {
        "n_samples": len(ordered),
        "n_splits": n_splits,
        "split_strategy": "temporal_cohort_walk_forward",
        "folds": fold_reports,
        "n_folds_scored": sum(1 for f in fold_reports if not f.get("skipped")),
        "n_samples_scored_out_of_fold": len(oof_true),
        "coverage": round(len(oof_true) / len(ordered), 6) if ordered else 0.0,
        "out_of_fold": aggregate,
    }


def causal_temporal_evaluate(
    samples: Sequence[TrainingSample],
    n_splits: int = 4,
    min_train_per_class: int = 3,
    min_test_per_class: int = 5,
    min_window: int = 10,
    model_factory: Optional[Any] = None,
    random_state: Optional[int] = None,
) -> Dict[str, Any]:
    """Chronological evaluation in which the training set is never newer
    than the test set.

    The point of a temporal split is to answer "how would this model have
    behaved on wallets it had not seen yet?". That question only has an
    answer if the training data really does predate the test data. A split
    that orders each class separately breaks that guarantee: when one class
    is sampled from recent activity and the other from a registry spanning
    years, the folds line up by class and the model ends up training on
    2026 wallets to predict 2018 ones. The result looks like a temporal
    evaluation but is not one.

    This implementation is deliberately strict:

    * The whole sample set is ordered by first observed activity.
    * The timeline is cut into **disjoint contiguous blocks**. A fold's test
      set is one such block; a fold's training set is **every sample
      strictly older than the first sample of that block** — never newer,
      never equal.
    * A block is only scored when its training set contains at least
      ``min_train_per_class`` of each class *and* the block itself contains
      at least ``min_test_per_class`` of each class, so PR-AUC is always
      defined on a window that can support it.

    The minimum class counts matter more than they look. A window holding
    three positives and a single negative can produce a PR-AUC of 1.0 by
    accident: the one negative has to be ranked last, and nothing else is
    required. Quoting such a number as the model's temporal performance is
    how a model that has learnt little ends up looking excellent, so
    blocks that thin are skipped and reported as skipped rather than
    scored.

    When the data cannot support a causally valid fold, the report says so
    instead of producing a number. That is the honest outcome when the two
    classes do not coexist in time — a sampling problem that no split can
    repair, and one the training report must surface rather than hide.

    Args:
        samples: Labelled samples, each with an ``first_seen`` timestamp.
        n_splits: Maximum number of blocks to cut the timeline into.
        min_train_per_class: Minimum positives/negatives in a training set.
        min_test_per_class: Minimum positives/negatives in a scored test
            block. Blocks thinner than this are skipped, not scored.
        min_window: Minimum number of samples in a test block.
        model_factory: Callable returning an unfitted
            :class:`SupervisedRiskModel`. Defaults to the class itself.
        random_state: Seed for the internal split inside each fold.

    Returns:
        A report with per-fold metrics, the aggregate out-of-fold metrics,
        the fraction of samples that received an out-of-fold score, and the
        class-conditional time ranges.
    """
    if not samples:
        raise ValueError("No samples to evaluate")

    ordered = sorted(samples, key=lambda s: s.first_seen)
    if len(ordered) < 10:
        return {
            "status": "not_enough_samples",
            "error": "not_enough_samples",
            "n_samples": len(ordered),
            "message": "Causal temporal evaluation needs at least 10 samples",
        }

    labels = [int(s.label) for s in ordered]
    n = len(ordered)
    factory = model_factory or (lambda: SupervisedRiskModel())

    def _counts(indices: Sequence[int]) -> Tuple[int, int]:
        positives = sum(labels[i] for i in indices)
        return positives, len(indices) - positives

    # Disjoint contiguous blocks of the ordered timeline. The blocks are
    # equal in size, so no sample is ever scored twice and the aggregate
    # out-of-fold metrics are computed over a population that is stated
    # exactly by the coverage figure.
    block_size = max(int(min_window), -(-n // max(1, int(n_splits))))
    blocks = [
        (start, min(start + block_size, n))
        for start in range(0, n, block_size)
    ]

    fold_reports: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    oof_true: List[int] = []
    oof_score: List[float] = []

    for block_index, (start, end) in enumerate(blocks):
        # Causal training set: strictly older than the window's first sample.
        train_indices = [
            i for i in range(n) if ordered[i].first_seen < ordered[start].first_seen
        ]
        train_pos, train_neg = _counts(train_indices)
        test_indices = list(range(start, end))
        test_pos, test_neg = _counts(test_indices)

        if train_pos < min_train_per_class or train_neg < min_train_per_class:
            # Too early in the timeline for a usable training set.
            reason = (
                "no_training_data"
                if not train_indices
                else "insufficient_training_balance"
            )
            fold_reports.append(
                {
                    "fold": block_index,
                    "skipped": True,
                    "reason": reason,
                    "n_train": len(train_indices),
                    "n_train_positive": train_pos,
                    "n_test": len(test_indices),
                    "n_test_positive": test_pos,
                    "test_start": ordered[start].first_seen.isoformat(),
                    "test_end": ordered[end - 1].first_seen.isoformat(),
                }
            )
            continue

        if test_pos < min_test_per_class or test_neg < min_test_per_class:
            # The window is too thin to carry a meaningful PR-AUC. Scoring
            # it anyway would manufacture a number out of two or three
            # samples.
            fold_reports.append(
                {
                    "fold": block_index,
                    "skipped": True,
                    "reason": "insufficient_test_balance",
                    "n_train": len(train_indices),
                    "n_train_positive": train_pos,
                    "n_test": len(test_indices),
                    "n_test_positive": test_pos,
                    "test_start": ordered[start].first_seen.isoformat(),
                    "test_end": ordered[end - 1].first_seen.isoformat(),
                }
            )
            continue

        train_samples = [ordered[i] for i in train_indices]
        test_samples = [ordered[i] for i in test_indices]
        train_labels = [labels[i] for i in train_indices]
        test_labels = [labels[i] for i in test_indices]

        model = factory()
        model.train(train_samples, save=False, random_state=random_state)

        X_test = model.build_matrix([s.features for s in test_samples])
        scores = model._predict_proba(X_test)

        report = binary_classification_report(
            test_labels, scores, threshold=DEFAULT_FLAG_THRESHOLD
        )
        report["fold"] = block_index
        report["n_train"] = len(train_samples)
        report["n_test"] = len(test_samples)
        report["n_train_positive"] = train_pos
        report["n_test_positive"] = sum(test_labels)
        report["train_positive_rate"] = round(
            train_pos / len(train_samples), 6
        ) if train_samples else None
        report["test_positive_rate"] = round(
            sum(test_labels) / len(test_samples), 6
        ) if test_samples else None
        report["train_end"] = train_samples[-1].first_seen.isoformat()
        report["test_start"] = test_samples[0].first_seen.isoformat()
        report["test_end"] = test_samples[-1].first_seen.isoformat()
        report["causal"] = train_samples[-1].first_seen < test_samples[0].first_seen
        fold_reports.append(report)

        oof_true.extend(test_labels)
        oof_score.extend(float(s) for s in scores)

    aggregate: Dict[str, Any] = {}
    if oof_true:
        aggregate = binary_classification_report(
            oof_true, oof_score, threshold=DEFAULT_FLAG_THRESHOLD
        )
        aggregate["pr_auc_ci"] = bootstrap_pr_auc_ci(oof_true, oof_score)

    positive_times = [
        s.first_seen for s in ordered if int(s.label) == 1
    ]
    negative_times = [
        s.first_seen for s in ordered if int(s.label) == 0
    ]
    time_ranges = {
        "positive": {
            "min": positive_times[0].isoformat() if positive_times else None,
            "max": positive_times[-1].isoformat() if positive_times else None,
        },
        "negative": {
            "min": negative_times[0].isoformat() if negative_times else None,
            "max": negative_times[-1].isoformat() if negative_times else None,
        },
    }

    scored_folds = [fold for fold in fold_reports if not fold.get("skipped")]
    scored_samples = sum(fold["n_test"] for fold in scored_folds)
    report: Dict[str, Any] = {
        "n_samples": n,
        "n_splits": n_splits,
        "n_blocks": len(blocks),
        "block_size": block_size,
        "min_test_per_class": min_test_per_class,
        "split_strategy": "causal_chronological",
        "causality_enforced": True,
        "folds": fold_reports,
        "skipped_folds": skipped,
        "n_folds_scored": len(scored_folds),
        "n_samples_scored_out_of_fold": scored_samples,
        "coverage": round(scored_samples / n, 6) if n else 0.0,
        "class_time_ranges": time_ranges,
        "out_of_fold": aggregate,
    }

    if not scored_folds:
        reasons = sorted(
            {fold.get("reason", "unknown") for fold in fold_reports}
        )
        report["status"] = "no_causal_folds"
        report["error"] = "no_causal_folds"
        report["message"] = (
            "No fold of this dataset satisfies the causal rule: every "
            "candidate window either lacks one of the classes, is too thin "
            "to carry a meaningful PR-AUC, or would require training on "
            "wallets that are newer than the ones being scored "
            f"(blocks skipped: {', '.join(reasons) or 'none'}). The classes "
            "do not coexist in time "
            f"(positives {time_ranges['positive']['min']} .. "
            f"{time_ranges['positive']['max']}, negatives "
            f"{time_ranges['negative']['min']} .. "
            f"{time_ranges['negative']['max']}). This is a sampling problem: "
            "the negatives were drawn from a different period than the "
            "positives. Re-harvest with the negatives sampled from the same "
            "period as the positives before quoting a temporal number."
        )
    else:
        report["status"] = "ok"
    return report


def random_split_evaluate(
    samples: Sequence[TrainingSample],
    n_splits: int = 5,
    test_size: float = 0.25,
    model_factory: Optional[Any] = None,
    random_state: Optional[int] = None,
) -> Dict[str, Any]:
    """Stratified random-split evaluation — the optimistic baseline.

    A random split lets the model see behaviourally near-identical wallets on
    both sides of the split, so its numbers are systematically optimistic
    compared with :func:`walk_forward_evaluate`. It is reported alongside
    the temporal split so the size of that optimism is visible rather than
    hidden.

    Returns:
        Out-of-fold metrics over ``n_splits`` random folds.
    """
    if not samples:
        raise ValueError("No samples to evaluate")

    from sklearn.model_selection import StratifiedKFold

    labels = np.array([s.label for s in samples], dtype=int)
    if min(int(labels.sum()), int((labels == 0).sum())) < n_splits:
        return {
            "error": "not_enough_samples",
            "n_samples": len(samples),
            "message": "Need at least n_splits samples per class",
        }

    factory = model_factory or (lambda: SupervisedRiskModel())
    splitter = StratifiedKFold(
        n_splits=n_splits, shuffle=True, random_state=random_state
    )

    oof_true: List[int] = []
    oof_score: List[float] = []
    fold_reports: List[Dict[str, Any]] = []

    for fold, (train_idx, test_idx) in enumerate(splitter.split(np.zeros(len(samples)), labels)):
        train_samples = [samples[i] for i in train_idx]
        test_samples = [samples[i] for i in test_idx]
        model = factory()
        try:
            model.train(train_samples, save=False, random_state=random_state)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Random-split fold {fold} failed to train: {exc}")
            continue
        X_test = model.build_matrix([s.features for s in test_samples])
        scores = model._predict_proba(X_test)
        y_test = [s.label for s in test_samples]
        report = binary_classification_report(
            y_test, scores, threshold=DEFAULT_FLAG_THRESHOLD
        )
        report["fold"] = fold
        report["n_train"] = len(train_samples)
        report["n_test"] = len(test_samples)
        fold_reports.append(report)
        oof_true.extend(y_test)
        oof_score.extend(float(s) for s in scores)

    return {
        "n_samples": len(samples),
        "n_splits": n_splits,
        "split_strategy": "stratified_random",
        "folds": fold_reports,
        "n_folds_scored": len(fold_reports),
        "n_samples_scored_out_of_fold": len(oof_true),
        "coverage": round(len(oof_true) / len(samples), 6) if samples else 0.0,
        "out_of_fold": (
            {
                **binary_classification_report(
                    oof_true, oof_score, threshold=DEFAULT_FLAG_THRESHOLD
                ),
                "pr_auc_ci": bootstrap_pr_auc_ci(oof_true, oof_score),
            }
            if oof_true
            else {}
        ),
    }
