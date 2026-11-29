#!/usr/bin/env python
"""Check the served risk model for population drift.

The model is fitted on a sample of one population and then keeps scoring a
moving one. Nothing in the serving path notices when the two diverge, so
this script measures the divergence: it takes the scores the engine has
actually produced (the ``supervised_risk_probability`` recorded on every
completed analysis), compares their distribution against the reference
distribution persisted inside the model bundle, and reports both the
population stability index and the Kolmogorov-Smirnov distance.

Usage:

    python scripts/check_risk_drift.py                 # last 30 days
    python scripts/check_risk_drift.py --days 7 --limit 1000
    python scripts/check_risk_drift.py --json-out docs/risk_drift.json

Exit codes: 0 = stable, 1 = drift alert, 2 = the check could not be run
(no model bundle, no reference distribution, or no scored analyses).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import joblib  # noqa: E402

from src.database.session import SessionLocal  # noqa: E402
from src.models import Analysis  # noqa: E402
from src.risk.monitoring import DriftMonitor  # noqa: E402
from src.utils.config import settings  # noqa: E402
from src.utils.logger import logger  # noqa: E402


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare served risk scores against the model's reference."
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="How far back to look for scored analyses (default: 30).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=2000,
        help="Maximum number of analyses to read (default: 2000).",
    )
    parser.add_argument(
        "--bins",
        type=int,
        default=10,
        help="Equal-frequency bins used by the PSI (default: 10).",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Write the drift report to this path as JSON.",
    )
    parser.add_argument(
        "--include-unreliable",
        action="store_true",
        help=(
            "Also include scores computed without sufficient wallet history. "
            "Off by default: those probabilities are the model's answer to an "
            "empty feature vector, not a measurement of the wallet."
        ),
    )
    return parser.parse_args(argv)


def load_reference_quantiles(path: Path) -> Optional[List[float]]:
    """Read the score-quantile reference grid out of a model bundle."""
    if not path.exists():
        return None
    bundle = joblib.load(str(path))
    if not isinstance(bundle, dict):
        return None
    reference = bundle.get("score_reference")
    if reference is None:
        return None
    return [float(value) for value in reference]


def extract_scores(
    details: List[Any],
    include_unreliable: bool = False,
) -> Dict[str, Any]:
    """Pull the supervised probabilities out of stored risk assessments.

    Args:
        details: The ``risk_assessment`` payloads of completed analyses.
        include_unreliable: Whether to keep probabilities that were
            computed without sufficient wallet history.

    Returns:
        The scores and the counts of what was skipped and why.
    """
    scores: List[float] = []
    skipped_unreliable = 0
    skipped_malformed = 0
    for detail in details:
        if not isinstance(detail, dict):
            skipped_malformed += 1
            continue
        if "supervised_risk_probability" not in detail:
            skipped_malformed += 1
            continue
        if (
            not include_unreliable
            and detail.get("supervised_probability_reliable") is False
        ):
            skipped_unreliable += 1
            continue
        try:
            value = float(detail["supervised_risk_probability"])
        except (TypeError, ValueError):
            skipped_malformed += 1
            continue
        scores.append(value)

    return {
        "scores": scores,
        "n_rows": len(details),
        "n_skipped_unreliable": skipped_unreliable,
        "n_skipped_malformed": skipped_malformed,
    }


def collect_scores(
    session,
    days: int,
    limit: int,
    include_unreliable: bool,
) -> Dict[str, Any]:
    """Pull the supervised probabilities recorded on completed analyses."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
    rows = (
        session.query(Analysis)
        .filter(Analysis.risk_assessment.isnot(None))
        .filter(Analysis.created_at >= cutoff.replace(tzinfo=None))
        .order_by(Analysis.created_at.desc())
        .limit(max(1, int(limit)))
        .all()
    )
    return extract_scores(
        [row.risk_assessment for row in rows],
        include_unreliable=include_unreliable,
    )


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    model_path = Path(settings.ML_SUPERVISED_MODEL_PATH)
    reference = load_reference_quantiles(model_path)
    if not reference:
        print(
            f"No score reference in {model_path} — the model was trained "
            "before the reference was persisted, or the bundle is missing. "
            "Retrain with scripts/train_risk_model.py to enable drift checks."
        )
        return 2

    session = SessionLocal()
    try:
        collected = collect_scores(
            session, args.days, args.limit, args.include_unreliable
        )
    finally:
        session.close()

    scores = collected["scores"]
    if not scores:
        print(
            f"No scored analyses in the last {args.days} days "
            f"({collected['n_rows']} rows examined, "
            f"{collected['n_skipped_malformed']} without a usable "
            "supervised probability). Nothing to compare."
        )
        return 2

    monitor = DriftMonitor.from_reference_quantiles(reference, bins=args.bins)
    report = monitor.check(scores)

    print(f"Reference     : {model_path}")
    print(f"Window        : last {args.days} days")
    print(f"Scored rows   : {len(scores)} of {collected['n_rows']} examined")
    if collected["n_skipped_unreliable"]:
        print(
            f"Skipped       : {collected['n_skipped_unreliable']} score(s) "
            "computed without sufficient history"
        )
    print(f"Status        : {report.status.upper()}")
    print(f"PSI           : {report.psi:.4f} "
          f"(warning {report.psi_threshold}, alert {report.psi_alert_threshold})")
    print(f"KS            : {report.ks:.4f} "
          f"(warning {report.ks_threshold}, alert {report.ks_alert_threshold})")
    if report.flags:
        print(f"Flags         : {', '.join(report.flags)}")
    print(f"Message       : {report.message}")

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "model_path": str(model_path),
            "window_days": args.days,
            "n_scores": len(scores),
            "n_rows_examined": collected["n_rows"],
            "n_skipped_unreliable": collected["n_skipped_unreliable"],
            "n_skipped_malformed": collected["n_skipped_malformed"],
            "report": report.to_dict(),
        }
        out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        print(f"\nWrote {out}")

    logger.info(
        f"Drift check: status={report.status} psi={report.psi:.4f} "
        f"ks={report.ks:.4f} n={len(scores)}"
    )
    return 1 if report.status == "alert" else 0


if __name__ == "__main__":
    raise SystemExit(main())
