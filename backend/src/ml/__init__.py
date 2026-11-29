"""
Spark MLlib Machine Learning layer for BlockWeave.

Modules:
    preprocessing: Distributed feature sanitization, log1p scaling, imputation, StandardScaler.
    anomaly_detection: Distributed Spark K-Means centroid-distance anomaly detection
        (with optional scikit-learn IsolationForest benchmark comparison).
    wallet_classifier: Supervised Spark MLlib classification comparing RandomForest,
        LogisticRegression, and Gradient-Boosted Trees.
    wallet_clustering: Distributed K-Means behavioural wallet clustering with Silhouette evaluation.
    model_evaluation: Holdout evaluation, confusion matrix, ROC curves, Python vs Spark benchmarks,
        and Matplotlib chart generation.
    model_registry: Versioned Spark PipelineModel persistence and metadata manifest.
    prediction_service: Unified batch and on-demand wallet ML inference service.
"""
from src.ml.anomaly_detection import SparkAnomalyDetector
from src.ml.model_registry import ModelRegistry
from src.ml.prediction_service import WalletMLPredictionService
from src.ml.wallet_classifier import SparkWalletClassifier
from src.ml.wallet_clustering import SparkWalletClusterer

__all__ = [
    "SparkAnomalyDetector",
    "SparkWalletClassifier",
    "SparkWalletClusterer",
    "ModelRegistry",
    "WalletMLPredictionService",
]
