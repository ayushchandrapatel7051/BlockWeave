"""
Behavioral anomaly detection using an Isolation Forest.

Scope
-----
This module detects *behavioral anomalies* — wallets whose behavioral feature
profile is unusual relative to the distribution the model was trained on. It
makes NO claim about illicit activity. An anomalous profile is evidence that a
wallet is behaviorally unusual and warrants a closer look; nothing more.

Known-risk signals (sanctioned-address matches) are handled separately by
``src.risk.intelligence`` and are intentionally NOT part of this feature
vector.

Pipeline
--------
1. ``extract_features`` delegates to ``src.risk.features.FeatureExtractor`` —
   the model never re-implements feature math.
2. Heavy-tailed features (see ``LOG_TRANSFORM_FEATURES``) get a ``log1p``
   transform, then all features are standardized. The exact same transform is
   applied at train and predict time because it is persisted in the joblib
   bundle. Raw ``WalletFeatures`` are always preserved for explanations.
3. Training baseline statistics (per-feature mean/std over the training set)
   are stored so ``predict_risk`` can emit deterministic, human-readable
   "elevated relative to baseline" findings alongside the model score.

Anomaly score mapping (documented)
-----------------------------------
``IsolationForest.decision_function`` returns a signed score where *higher =
more normal* and *lower (negative) = more anomalous*. We map it to a 0..100
"behavioral anomaly score" (higher = more anomalous) with a fixed, documented
transform:

    anomaly_score = clip(50 - decision_function * SCORE_SCALE, 0, 100)

The offset 50 anchors the model's own decision boundary (``decision_function
== 0``) at the mid-point of the scale, and ``SCORE_SCALE`` spreads typical
scores across the range. This is a normalized anomaly score, NOT a probability
of crime.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from src.blockchain.base import Transaction
from src.risk.features import (
    EVIDENCE_BEHAVIORAL,
    EVIDENCE_LIMITED,
    LOG_TRANSFORM_FEATURES,
    MODEL_FEATURES,
    FeatureExtractor,
    GraphFeatures,
    WalletFeatures,
)
from src.utils.config import settings
from src.utils.logger import logger

# Multiplier controlling how sharply decision_function maps onto 0..100.
SCORE_SCALE = 100.0

# Number of standard deviations above the training mean at which a raw feature
# is called "elevated relative to baseline" in findings.
FINDING_SIGMA = 2.0

# Human-readable phrasing for elevated features. Deliberately neutral: these
# describe behavioral deviation, never illicit intent.
FINDING_LABELS: Dict[str, str] = {
    "transaction_count": "transaction count elevated relative to behavioral baseline",
    "total_volume": "total transaction volume elevated relative to behavioral baseline",
    "avg_tx_value": "average transaction value elevated relative to behavioral baseline",
    "median_tx_value": "median transaction value elevated relative to behavioral baseline",
    "std_tx_value": "transaction value dispersion elevated relative to behavioral baseline",
    "max_tx_value": "largest transaction value elevated relative to behavioral baseline",
    "active_days": "active-day count elevated relative to behavioral baseline",
    "wallet_age_days": "wallet age elevated relative to behavioral baseline",
    "avg_time_between_tx": "average inter-transaction gap elevated relative to behavioral baseline",
    "tx_velocity_per_hour": "transaction velocity elevated relative to behavioral baseline",
    "burst_frequency": "bursty-transaction frequency elevated relative to behavioral baseline",
    "in_out_ratio": "inflow/outflow balance skewed relative to behavioral baseline",
    "largest_inflow_ratio": "inflow concentration elevated relative to behavioral baseline",
    "repeated_amount_ratio": "repeated-amount behavior elevated relative to behavioral baseline",
    "rapid_pass_through_ratio": "rapid pass-through behavior elevated relative to behavioral baseline",
    "unique_counterparties": "unique-counterparty count elevated relative to behavioral baseline",
}


@dataclass
class RiskPrediction:
    """Structured behavioral-anomaly prediction for one wallet."""

    anomaly_score: float                 # 0..100 (higher = more anomalous)
    is_anomalous: bool
    findings: List[str] = field(default_factory=list)
    evidence_quality: str = EVIDENCE_BEHAVIORAL
    model_available: bool = True
    raw_features: Dict[str, float] = field(default_factory=dict)
    data_completeness: float = 0.0
    sufficient_history: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "anomaly_score": round(self.anomaly_score, 2),
            "is_anomalous": self.is_anomalous,
            "findings": list(self.findings),
            "evidence_quality": self.evidence_quality,
            "model_available": self.model_available,
            "data_completeness": round(self.data_completeness, 3),
            "sufficient_history": self.sufficient_history,
        }


class MLAnomalyDetector:
    """Train / persist / load / predict a behavioral Isolation Forest.

    The detector is safe to instantiate even when no model has been trained
    yet: ``predict_risk`` degrades gracefully and reports
    ``model_available=False`` instead of raising.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        contamination: Optional[float] = None,
        n_estimators: Optional[int] = None,
        random_state: Optional[int] = None,
        extractor: Optional[FeatureExtractor] = None,
        auto_load: bool = True,
    ) -> None:
        self.model_path = Path(model_path or settings.ML_MODEL_PATH)
        self.contamination = (
            contamination if contamination is not None
            else settings.ML_CONTAMINATION
        )
        self.n_estimators = (
            n_estimators if n_estimators is not None
            else settings.ML_N_ESTIMATORS
        )
        self.random_state = (
            random_state if random_state is not None
            else settings.ML_RANDOM_STATE
        )
        self.extractor = extractor or FeatureExtractor()

        # Which columns get the log1p transform. Overwritten from the
        # persisted bundle on load() so that a trained model always uses the
        # transform it was trained with.
        self._log_transform_features = frozenset(LOG_TRANSFORM_FEATURES)

        # Populated by train() or load().
        self._model = None                       # sklearn IsolationForest
        self._feature_means: Optional[np.ndarray] = None   # transformed space
        self._feature_stds: Optional[np.ndarray] = None    # transformed space
        self._raw_means: Optional[np.ndarray] = None       # raw space (findings)
        self._raw_stds: Optional[np.ndarray] = None        # raw space (findings)
        self._trained_at: Optional[str] = None
        self._n_training_samples: int = 0

        if auto_load:
            self.load(silent=True)

    # -- properties ---------------------------------------------------------

    @property
    def is_ready(self) -> bool:
        """True when a usable model + baseline statistics are loaded."""
        return self._model is not None and self._feature_means is not None

    # -- feature extraction -------------------------------------------------

    def extract_features(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        graph_features: Optional[GraphFeatures] = None,
    ) -> WalletFeatures:
        """Delegate to the shared feature engineering code (no duplication)."""
        return self.extractor.extract(
            wallet_address=wallet_address,
            chain=chain,
            transactions=transactions,
            graph_features=graph_features,
        )

    # -- transforms ---------------------------------------------------------

    def _apply_log_transform(self, matrix: np.ndarray) -> np.ndarray:
        """Apply log1p to the heavy-tailed columns; leave the rest intact.

        The set of transformed columns is taken from ``self._log_transform_features``
        — the value that was **persisted with the model**, not the module-level
        constant. Reading the constant here would silently change the feature
        space of an already-trained model whenever the constant is edited,
        corrupting every score produced from that bundle.
        """
        out = np.array(matrix, dtype=float, copy=True)
        for idx, name in enumerate(MODEL_FEATURES):
            if name in self._log_transform_features:
                col = out[:, idx]
                # Features may be non-negative; clip tiny negatives from noise.
                col = np.clip(col, 0.0, None)
                out[:, idx] = np.log1p(col)
        return out

    def _standardize(self, matrix: np.ndarray) -> np.ndarray:
        """Standardize using stored training mean/std (transformed space)."""
        assert self._feature_means is not None and self._feature_stds is not None
        stds = np.where(self._feature_stds == 0, 1.0, self._feature_stds)
        return (matrix - self._feature_means) / stds

    def _prepare_matrix(self, raw_matrix: np.ndarray) -> np.ndarray:
        """Full transform: sanitize -> log1p -> standardize."""
        clean = np.nan_to_num(
            np.array(raw_matrix, dtype=float),
            nan=0.0, posinf=0.0, neginf=0.0,
        )
        transformed = self._apply_log_transform(clean)
        return self._standardize(transformed)

    # -- training -----------------------------------------------------------

    def train(
        self,
        feature_rows: List[WalletFeatures],
        save: bool = True,
    ) -> Dict[str, Any]:
        """Fit the Isolation Forest on behavioral feature rows.

        Args:
            feature_rows: Pre-extracted :class:`WalletFeatures` (use
                :meth:`extract_features` upstream). Unsupervised — no labels.
            save: Persist the fitted bundle to ``model_path`` when True.

        Returns:
            Training metadata (sample count, feature count, model path, ...).
        """
        from sklearn.ensemble import IsolationForest

        if not feature_rows:
            raise ValueError("Cannot train on an empty feature set")

        # Training always uses the current module-level transform spec.
        self._log_transform_features = frozenset(LOG_TRANSFORM_FEATURES)

        raw_matrix = np.array(
            [wf.model_vector() for wf in feature_rows], dtype=float
        )
        raw_matrix = np.nan_to_num(
            raw_matrix, nan=0.0, posinf=0.0, neginf=0.0
        )

        # Baseline stats in RAW space power the human-readable findings.
        self._raw_means = raw_matrix.mean(axis=0)
        self._raw_stds = raw_matrix.std(axis=0, ddof=0)

        # Fit transform statistics in the LOG space the model sees.
        transformed = self._apply_log_transform(raw_matrix)
        self._feature_means = transformed.mean(axis=0)
        self._feature_stds = transformed.std(axis=0, ddof=0)

        standardized = self._standardize(transformed)

        self._model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=-1,
        )
        self._model.fit(standardized)

        self._trained_at = datetime.now(timezone.utc).isoformat()
        self._n_training_samples = len(feature_rows)

        meta = {
            "trained_at": self._trained_at,
            "n_training_samples": self._n_training_samples,
            "n_features": len(MODEL_FEATURES),
            "contamination": self.contamination,
            "n_estimators": self.n_estimators,
            "random_state": self.random_state,
            "model_path": str(self.model_path),
            "saved": False,
        }

        if save:
            self.save()
            meta["saved"] = True

        logger.info(
            f"Trained behavioral IsolationForest on "
            f"{self._n_training_samples} samples "
            f"({len(MODEL_FEATURES)} features)"
        )
        return meta

    # -- persistence --------------------------------------------------------

    def save(self) -> str:
        """Persist the fitted model + baseline stats via joblib."""
        import joblib

        if self._model is None:
            raise RuntimeError("No trained model to save")

        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        bundle = {
            "version": 2,
            "model": self._model,
            "feature_names": list(MODEL_FEATURES),
            "log_transform_features": sorted(self._log_transform_features),
            "feature_means": self._feature_means,
            "feature_stds": self._feature_stds,
            "raw_means": self._raw_means,
            "raw_stds": self._raw_stds,
            "trained_at": self._trained_at,
            "n_training_samples": self._n_training_samples,
            "contamination": self.contamination,
            "n_estimators": self.n_estimators,
            "random_state": self.random_state,
            "score_scale": SCORE_SCALE,
        }
        joblib.dump(bundle, self.model_path)
        logger.info(f"Saved anomaly model to {self.model_path}")
        return str(self.model_path)

    def load(self, silent: bool = False) -> bool:
        """Load a persisted model bundle. Returns True on success.

        A missing or incompatible file is not fatal — the detector simply
        reports ``model_available=False`` at prediction time.
        """
        import joblib

        if not self.model_path.exists():
            if not silent:
                logger.warning(f"No anomaly model found at {self.model_path}")
            return False

        try:
            bundle = joblib.load(self.model_path)
            stored_features = bundle.get("feature_names")
            if stored_features != list(MODEL_FEATURES):
                logger.error(
                    "Anomaly model feature schema mismatch — refusing to load. "
                    "Retrain the model."
                )
                return False

            stored_transform = bundle.get("log_transform_features")
            if stored_transform is None:
                logger.error(
                    "Anomaly model bundle has no persisted log-transform "
                    "specification — refusing to load, because the feature "
                    "space cannot be guaranteed. Retrain the model."
                )
                return False
            self._log_transform_features = frozenset(stored_transform)
            self._model = bundle["model"]
            self._feature_means = bundle["feature_means"]
            self._feature_stds = bundle["feature_stds"]
            self._raw_means = bundle.get("raw_means")
            self._raw_stds = bundle.get("raw_stds")
            self._trained_at = bundle.get("trained_at")
            self._n_training_samples = bundle.get("n_training_samples", 0)
            self.contamination = bundle.get("contamination", self.contamination)
            self.n_estimators = bundle.get("n_estimators", self.n_estimators)
            self.random_state = bundle.get("random_state", self.random_state)
            logger.info(
                f"Loaded anomaly model from {self.model_path} "
                f"(trained {self._trained_at}, "
                f"{self._n_training_samples} samples)"
            )
            return True
        except Exception as exc:  # pragma: no cover - defensive
            logger.error(f"Failed to load anomaly model: {exc}")
            self._model = None
            return False

    # -- scoring ------------------------------------------------------------

    def _to_anomaly_score(self, decision_value: float) -> float:
        """Map IsolationForest decision_function output to 0..100.

        Higher decision_function => more normal; we invert so higher score =>
        more anomalous. See module docstring for the exact rationale.
        """
        score = 50.0 - float(decision_value) * SCORE_SCALE
        return float(min(100.0, max(0.0, score)))

    def _build_findings(self, features: WalletFeatures) -> List[str]:
        """Deterministic 'elevated vs baseline' observations (neutral wording).

        Uses stored RAW-space mean/std. A feature is reported when it sits
        ``FINDING_SIGMA`` standard deviations or more above the training mean.
        These are behavioral observations, never claims of illicit behavior.
        """
        findings: List[str] = []
        if self._raw_means is None or self._raw_stds is None:
            return findings

        raw = features.raw_feature_dict()
        for idx, name in enumerate(MODEL_FEATURES):
            std = self._raw_stds[idx]
            if std <= 0:
                continue
            z = (raw[name] - self._raw_means[idx]) / std
            if z >= FINDING_SIGMA:
                label = FINDING_LABELS.get(name)
                if label:
                    findings.append(label)
        return findings

    def predict_risk(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        graph_features: Optional[GraphFeatures] = None,
        features: Optional[WalletFeatures] = None,
    ) -> RiskPrediction:
        """Produce a behavioral anomaly prediction for a wallet.

        Either pass raw ``transactions`` (features are extracted internally)
        or a pre-computed ``features`` record. The result is always finite and
        never raises for ordinary inputs.
        """
        if features is None:
            features = self.extract_features(
                wallet_address=wallet_address,
                chain=chain,
                transactions=transactions,
                graph_features=graph_features,
            )

        raw_features = features.raw_feature_dict()

        # No trained model available — behavioral score cannot be computed.
        if not self.is_ready:
            return RiskPrediction(
                anomaly_score=0.0,
                is_anomalous=False,
                findings=[],
                evidence_quality=EVIDENCE_LIMITED,
                model_available=False,
                raw_features=raw_features,
                data_completeness=features.data_completeness,
                sufficient_history=features.sufficient_history,
            )

        # Too little history for a confident behavioral call. We still return
        # the model's score for transparency but flag it as limited evidence
        # and suppress the boolean anomaly flag so thin data can't drive a
        # confident classification.
        limited = not features.sufficient_history

        raw_vector = np.array([features.model_vector()], dtype=float)
        prepared = self._prepare_matrix(raw_vector)
        decision_value = float(self._model.decision_function(prepared)[0])
        anomaly_score = self._to_anomaly_score(decision_value)

        model_flag = bool(self._model.predict(prepared)[0] == -1)
        is_anomalous = model_flag and not limited

        findings = self._build_findings(features) if not limited else []

        evidence_quality = EVIDENCE_LIMITED if limited else EVIDENCE_BEHAVIORAL

        return RiskPrediction(
            anomaly_score=anomaly_score,
            is_anomalous=is_anomalous,
            findings=findings,
            evidence_quality=evidence_quality,
            model_available=True,
            raw_features=raw_features,
            data_completeness=features.data_completeness,
            sufficient_history=features.sufficient_history,
        )
