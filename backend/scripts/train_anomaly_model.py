#!/usr/bin/env python
"""
Train the behavioral anomaly (Isolation Forest) model.

DEVELOPMENT / DEMO USE. By default this trains on SYNTHETIC wallets (see
``src.risk.synthetic_data``) purely to prove the pipeline works — training,
joblib save/reload, prediction, and a sensible normal-vs-anomalous gap. The
resulting model must NOT be presented as real-world accurate; retrain on a
curated dataset before drawing operational conclusions.

Usage (from backend/, venv active):
    python -m scripts.train_anomaly_model
    python -m scripts.train_anomaly_model --normal 80 --anomalous 8
    python -m scripts.train_anomaly_model --output models/anomaly_detector.joblib
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.risk.features import FeatureExtractor  # noqa: E402
from src.risk.ml_scoring import MLAnomalyDetector  # noqa: E402
from src.risk.synthetic_data import generate_dataset  # noqa: E402
from src.utils.config import settings  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Train behavioral anomaly model")
    ap.add_argument("--normal", type=int, default=50, help="synthetic normal wallets")
    ap.add_argument("--anomalous", type=int, default=5, help="synthetic anomalous wallets")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--output", default=settings.ML_MODEL_PATH, help="joblib output path")
    args = ap.parse_args()

    print("=" * 70)
    print("Behavioral anomaly model training  (SYNTHETIC / DEVELOPMENT DATA)")
    print("=" * 70)
    print("WARNING: synthetic data only - not representative of real accuracy.\n")

    extractor = FeatureExtractor()
    dataset = generate_dataset(
        n_normal=args.normal, n_anomalous=args.anomalous, seed=args.seed
    )
    print(f"  synthetic wallets      : {len(dataset)}")

    feature_rows = [
        extractor.extract(wallet, "ethereum", txs) for wallet, _, txs in dataset
    ]

    detector = MLAnomalyDetector(model_path=args.output, auto_load=False)
    meta = detector.train(feature_rows, save=True)

    print(f"  trained_at             : {meta['trained_at']}")
    print(f"  training samples       : {meta['n_training_samples']}")
    print(f"  features               : {meta['n_features']}")
    print(f"  contamination          : {meta['contamination']}")
    print(f"  n_estimators           : {meta['n_estimators']}")
    print(f"  model saved to         : {meta['model_path']}")

    # Reload from disk to prove persistence works, then sanity-check.
    reloaded = MLAnomalyDetector(model_path=args.output, auto_load=True)
    if not reloaded.is_ready:
        print("\nFAILED: model did not reload correctly", file=sys.stderr)
        return 1

    print("\nSanity check (mean anomaly score by synthetic kind):")
    scores = {"normal": [], "anomalous": []}
    for wallet, kind, txs in dataset:
        pred = reloaded.predict_risk(wallet, "ethereum", txs)
        scores[kind].append(pred.anomaly_score)

    for kind, values in scores.items():
        if values:
            avg = sum(values) / len(values)
            print(f"  {kind:10s}: mean={avg:6.2f}  min={min(values):6.2f}  max={max(values):6.2f}")

    normal_avg = sum(scores["normal"]) / len(scores["normal"]) if scores["normal"] else 0
    anom_avg = sum(scores["anomalous"]) / len(scores["anomalous"]) if scores["anomalous"] else 0
    if anom_avg > normal_avg:
        print("\nOK: anomalous synthetic wallets score higher than normal ones.")
    else:
        print("\nNOTE: expected anomalous > normal; adjust synthetic params/seed.")

    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
