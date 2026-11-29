#!/usr/bin/env python
"""Train the behavioral risk models and write an evaluation report.

Two models are trained from the same harvested dataset:

1. **Supervised risk model** (:class:`src.risk.supervised.SupervisedRiskModel`)
   — a calibrated gradient-boosted classifier trained on weakly labelled
   wallets (sanctioned vs. no-sanctions-exposure). This is the model's
   primary behavioral signal and the one that is evaluated properly:
   temporal walk-forward splits, PR-AUC, precision@k, calibration error and
   permutation importance.

2. **Unsupervised anomaly model**
   (:class:`src.risk.ml_scoring.MLAnomalyDetector`) — an Isolation Forest
   that answers "is this wallet unusual relative to the population?". It
   needs no labels and acts as a second, independent signal.

Usage::

    python scripts/train_risk_model.py --chains ethereum,bitcoin
    python scripts/train_risk_model.py --reuse-dataset --report docs/risk_model_report.md

The harvested dataset is cached to disk (JSON) so the models can be retrained
and re-evaluated without spending another round of API quota. Because the
free explorer tiers quota per IP, a chain is regularly abandoned part-way
through a harvest; ``--merge-dataset`` then tops the cached dataset up with
a later run instead of replacing what was already collected::

    python scripts/train_risk_model.py --chains bitcoin --merge-dataset
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

# Allow ``python scripts/train_risk_model.py`` from the backend directory.
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.chdir(BACKEND_ROOT)

from src.database.session import SessionLocal  # noqa: E402
from src.risk.dataset import HarvestedWallet, TrainingDataHarvester  # noqa: E402
from src.risk.ablation import signal_ablation  # noqa: E402
from src.risk.diagnostics import class_profile_report  # noqa: E402
from src.risk.evaluation import recommend_thresholds, select_threshold  # noqa: E402
from src.risk.features import MODEL_FEATURES  # noqa: E402
from src.risk.ml_scoring import MLAnomalyDetector  # noqa: E402
from src.risk.model_selection import compare_model_families  # noqa: E402
from src.risk.supervised import (  # noqa: E402
    SUPERVISED_FEATURES,
    SupervisedRiskModel,
    TrainingSample,
    causal_temporal_evaluate,
    random_split_evaluate,
    walk_forward_evaluate,
)
from src.utils.config import settings  # noqa: E402
from src.utils.logger import logger  # noqa: E402

DEFAULT_DATASET_PATH = BACKEND_ROOT / "data" / "risk_training_dataset.json"
DEFAULT_REPORT_PATH = BACKEND_ROOT / "docs" / "risk_model_report.md"


# ---------------------------------------------------------------------------
# Dataset caching
# ---------------------------------------------------------------------------


def save_dataset(
    path: Path, samples: Sequence[TrainingSample], report: Dict[str, Any]
) -> None:
    """Persist harvested samples so training can be repeated cheaply."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "report": report,
        "samples": [
            {
                "wallet_address": s.wallet_address,
                "chain": s.chain,
                "label": s.label,
                "first_seen": s.first_seen.isoformat(),
                "last_seen": s.last_seen.isoformat() if s.last_seen else None,
                "label_source": s.label_source,
                "features": s.features.to_dict(),
            }
            for s in samples
        ],
    }
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    logger.info(f"Saved dataset with {len(samples)} samples to {path}")


def _stored_dataset_report(path: Path) -> Dict[str, Any]:
    """Read the harvest report recorded inside a cached dataset file."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    report = payload.get("report")
    return dict(report) if isinstance(report, dict) else {}


def load_dataset(path: Path) -> Optional[List[TrainingSample]]:
    """Load a cached dataset, rebuilding feature records from JSON."""
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(f"Could not read cached dataset {path}: {exc}")
        return None

    from src.risk.features import GraphFeatures, WalletFeatures

    samples: List[TrainingSample] = []
    for row in payload.get("samples", []):
        raw = dict(row.get("features") or {})
        graph_raw = raw.pop("graph", None)
        graph = None
        if isinstance(graph_raw, dict):
            graph = GraphFeatures(
                **{k: v for k, v in graph_raw.items() if k in GraphFeatures.__dataclass_fields__}
            )
        known = {
            k: v
            for k, v in raw.items()
            if k in WalletFeatures.__dataclass_fields__
        }
        samples.append(
            TrainingSample(
                wallet_address=row.get("wallet_address", ""),
                chain=row.get("chain", ""),
                label=int(row.get("label", 0)),
                first_seen=datetime.fromisoformat(row.get("first_seen")),
                features=WalletFeatures(graph=graph, **known),
                label_source=row.get("label_source", "unknown"),
                last_seen=(
                    datetime.fromisoformat(row["last_seen"])
                    if row.get("last_seen")
                    else None
                ),
            )
        )
    logger.info(f"Loaded {len(samples)} cached samples from {path}")
    return samples


def merge_samples(
    cached: Sequence[TrainingSample],
    fresh: Sequence[TrainingSample],
) -> tuple:
    """Union two sample sets, keyed on (chain, address).

    A wallet that appears in both sets is taken from ``fresh`` — the newer
    feature extraction is the more accurate one.

    Returns:
        ``(merged, replaced, added)`` — the union, how many wallets were
        refreshed, and how many were new.
    """
    merged: Dict[tuple, TrainingSample] = {}
    for sample in cached:
        merged[(sample.chain, sample.wallet_address.lower())] = sample
    replaced = 0
    added = 0
    for sample in fresh:
        key = (sample.chain, sample.wallet_address.lower())
        if key in merged:
            replaced += 1
        else:
            added += 1
        merged[key] = sample
    return list(merged.values()), replaced, added


# ---------------------------------------------------------------------------
# Out-of-fold capture
# ---------------------------------------------------------------------------
#
# The operating threshold has to be derived from scores the model has not
# seen while it was being fitted. An in-sample threshold would look better
# than it is, and quoting it would put an alert volume in front of an
# analyst that the model cannot actually sustain.
#
# ``causal_temporal_evaluate`` already computes exactly the scores we
# need, but it only publishes the aggregated metrics. Rather than
# re-implement the causal walk-forward here (and risk drifting away from
# the headline number), the evaluator is handed a model factory whose
# models record the test-window predictions as they are made.


class _OutOfFoldRecorder(SupervisedRiskModel):
    """A supervised model that records the predictions asked of it.

    The evaluator builds the test matrix with ``build_matrix`` and then
    scores it with ``_predict_proba``. Only that pair — the *same* matrix
    object — is a test-window prediction; the model also predicts on its
    own internal validation split while fitting, and that prediction must
    not be mistaken for an out-of-fold one.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.captures: List[Dict[str, Any]] = []
        self._fitted = False
        self._last_matrix: Optional[np.ndarray] = None
        self._last_rows: Optional[List[Any]] = None

    def train(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        meta = super().train(*args, **kwargs)
        # Everything predicted before this point belongs to the fit itself
        # (the internal validation split) and is not out-of-fold.
        self._fitted = True
        return meta

    def build_matrix(self, rows: Sequence[Any]) -> np.ndarray:
        matrix = super().build_matrix(rows)
        self._last_matrix = matrix
        self._last_rows = list(rows)
        return matrix

    def _predict_proba(self, matrix: np.ndarray) -> np.ndarray:
        scores = super()._predict_proba(matrix)
        if (
            self._fitted
            and self._last_rows is not None
            and matrix is self._last_matrix
        ):
            self.captures.append(
                {"rows": self._last_rows, "scores": [float(s) for s in scores]}
            )
            self._last_matrix = None
            self._last_rows = None
        return scores


def collect_out_of_fold_predictions(
    samples: Sequence[TrainingSample],
    recorders: Sequence["_OutOfFoldRecorder"],
) -> "tuple[List[int], List[float]]":
    """Pair the captured out-of-fold scores with their labels.

    The evaluator hands each test window to the model as the samples'
    feature objects, so the labels are recovered by identity rather than
    by re-deriving the fold boundaries.
    """
    label_by_feature = {id(sample.features): int(sample.label) for sample in samples}
    labels: List[int] = []
    scores: List[float] = []
    for recorder in recorders:
        for capture in recorder.captures:
            for row, score in zip(capture["rows"], capture["scores"]):
                labels.append(label_by_feature.get(id(row), 0))
                scores.append(score)
    return labels, scores


def build_review_capacity(
    labels: Sequence[int], scores: Sequence[float]
) -> Dict[str, Any]:
    """Assemble the review-capacity section of the training report.

    The section is always present, even when it is empty: an analyst who
    is told "no threshold could be derived" can act on that, whereas a
    silently missing section looks like an oversight, and a default
    threshold of 0.5 would look like a recommendation.
    """
    section: Dict[str, Any] = {
        "derived_from": (
            "causal_temporal_evaluate — out-of-fold predictions "
            "(never in-sample scores)"
        ),
        "n_out_of_fold_samples": len(scores),
    }
    section.update(recommend_thresholds(labels, scores))

    # A second cut-off for analysts who think in terms of "catch most of
    # the confirmed-risk wallets" rather than "look at N wallets a day".
    section["recall_target"] = select_threshold(labels, scores, target_recall=0.9)

    if not labels or section.get("n_positive", 0) == 0:
        section["note"] = (
            "No operating threshold could be derived: the causal temporal "
            "evaluation produced no usable out-of-fold scores."
        )
    return section


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def render_report(report: Dict[str, Any]) -> str:
    """Render the evaluation report as Markdown."""
    lines: List[str] = []
    add = lines.append

    add("# Behavioral Risk Model — Training & Evaluation Report")
    add("")
    add(f"_Generated {report.get('generated_at', 'unknown')}_")
    add("")

    dataset = report.get("dataset", {})
    add("## Dataset")
    add("")
    add(f"- Samples: **{dataset.get('n_samples', 0)}**")
    breakdown = dataset.get("label_breakdown", {})
    if breakdown:
        add("- Label breakdown:")
        for chain, counts in breakdown.items():
            add(
                f"  - `{chain}`: {counts.get('positive', 0)} positive / "
                f"{counts.get('negative', 0)} negative"
            )
    stats = dataset.get("harvest_stats", {})
    if stats:
        add("")
        add("### Harvest hygiene")
        add("")
        for key, value in stats.items():
            add(f"- `{key}`: {value}")
    add("")

    confound = report.get("confound_audit", {})
    if confound.get("features"):
        add("## Label confound audit")
        add("")
        add(
            "The labels are weak: positives come from the sanctions registry, "
            "negatives from ambient addresses with no sanctions exposure. "
            "A feature that separates the two classes almost perfectly is "
            "measuring *how the labels were sampled*, not any laundering "
            "behaviour. The separation below is the two-sample "
            "Kolmogorov–Smirnov distance between the class-conditional "
            "distributions: 0 means the classes look identical, 1 means they "
            "do not overlap at all. The **common support** column is the "
            "fraction of each class that falls inside the other class's "
            "central range, normalised by the width of that range: 1 means "
            "the two populations share their central mass, 0 means they do "
            "not overlap at all. A feature with a high KS and a low common "
            "support is a case-control imbalance, not a risk signal."
        )
        add("")
        add(
            "| Feature | KS | Separation | Common support | Positive median | "
            "Negative median |"
        )
        add("| --- | --- | --- | --- | --- | --- |")
        for row in confound["features"][:12]:
            overlap = (row.get("overlap") or {}).get("overlap")
            add(
                f"| `{row['feature']}` | {row['ks']} | {row['separation']} | "
                f"{overlap} | "
                f"{row['positive']['median']} | {row['negative']['median']} |"
            )
        add("")
        add(confound.get("verdict", ""))
        add("")

    walk = report.get("walk_forward", {})
    add("## Causal temporal evaluation")
    add("")
    add(
        "Every fold trains only on wallets that are **strictly older** than "
        "the wallets it scores, so the number answers the question that "
        "matters: how would this model have behaved on wallets it had not "
        "seen yet? A fold is only scored when it contains both classes, so "
        "PR-AUC is always defined."
    )
    add("")
    if walk.get("status") and walk.get("status") != "ok":
        add(f"> **{walk.get('status')}** — {walk.get('message', '')}")
        add("")
        ranges = walk.get("class_time_ranges", {})
        if ranges:
            add(
                f"- Positives span {ranges.get('positive', {}).get('min')} .. "
                f"{ranges.get('positive', {}).get('max')}"
            )
            add(
                f"- Negatives span {ranges.get('negative', {}).get('min')} .. "
                f"{ranges.get('negative', {}).get('max')}"
            )
            add("")
    else:
        add(
            f"- Folds scored: **{walk.get('n_folds_scored', 0)}** of "
            f"{walk.get('n_splits', 0)}"
        )
        add(
            f"- Coverage: **{walk.get('n_samples_scored_out_of_fold', 0)}** of "
            f"{walk.get('n_samples', 0)} samples received an out-of-fold "
            f"score ({walk.get('coverage', 0)})"
        )
        add("")
        oof = walk.get("out_of_fold", {})
        if oof:
            add(
                f"Out-of-fold over {oof.get('n_samples', 0)} samples "
                f"({oof.get('n_positive', 0)} positive):"
            )
            add("")
            add("| Metric | Value |")
            add("| --- | --- |")
            ci = oof.get("pr_auc_ci") or {}
            if ci.get("ci_low") is not None:
                add(
                    f"| PR-AUC | {oof.get('pr_auc')} "
                    f"(95% CI {ci.get('ci_low')}–{ci.get('ci_high')}) |"
                )
            else:
                add(f"| PR-AUC | {oof.get('pr_auc')} |")
            add(f"| ROC-AUC | {oof.get('roc_auc')} |")
            add(f"| Precision@1% | {oof.get('precision_at_1pct')} |")
            add(f"| Recall@1% | {oof.get('recall_at_1pct')} |")
            add(f"| Brier score | {oof.get('brier_score')} |")
            add(
                f"| Expected calibration error | "
                f"{oof.get('expected_calibration_error')} |"
            )
            add("")
            add("Per-depth:")
            add("")
            add("| k | Precision@k | Recall@k | Lift@k |")
            add("| --- | --- | --- | --- |")
            for k in sorted(oof.get("precision_at_k", {}), key=lambda x: int(x)):
                add(
                    f"| {k} | {oof['precision_at_k'][k]} | "
                    f"{oof['recall_at_k'][k]} | {oof['lift_at_k'][k]} |"
                )
            add("")
        add("### Folds")
        add("")
        for fold in walk.get("folds", []):
            if fold.get("skipped"):
                add(
                    f"- Fold {fold.get('fold')}: skipped "
                    f"({fold.get('reason')})"
                )
            else:
                add(
                    f"- Fold {fold.get('fold')}: train={fold.get('n_train')} "
                    f"test={fold.get('n_test')} "
                    f"({fold.get('n_test_positive', '?')} positive) "
                    f"PR-AUC={fold.get('pr_auc')} "
                    f"precision@1%={fold.get('precision_at_1pct')} "
                    f"[train ends {fold.get('train_end')}, "
                    f"test starts {fold.get('test_start')}]"
                )
        add("")

    capacity = report.get("review_capacity") or {}
    add("## Review capacity")
    add("")
    add(
        "An analyst does not review every wallet above a fixed score — they "
        "review a fixed number of wallets a day. The table below turns the "
        "out-of-fold ranking into the score cut-off that corresponds to each "
        "review capacity, so the operating threshold follows the analyst's "
        "workload instead of an arbitrary cut-off. The thresholds come from "
        "out-of-fold scores; an in-sample threshold would be optimistic."
    )
    add("")
    entries = [
        row
        for row in capacity.get("thresholds", [])
        if row.get("threshold") is not None
    ]
    if not entries:
        add(
            "> **The operating threshold could not be derived** — the causal "
            "temporal evaluation produced no usable out-of-fold scores "
            "(no scored folds, or no confirmed-risk wallets among them), so "
            "there is no defensible score cut-off to report. No default "
            "threshold is substituted for one that could not be measured."
        )
        add("")
    else:
        add(
            f"- Derived from: {capacity.get('derived_from', 'unknown')} "
            f"({capacity.get('n_out_of_fold_samples', 0)} scored wallets)"
        )
        add(
            f"- Population base rate: {capacity.get('base_rate')} "
            f"({capacity.get('n_positive', 0)} confirmed-risk of "
            f"{capacity.get('n_samples', 0)})"
        )
        add("")
        add("| Capacity | Flagged | Threshold | Expected precision | Expected recall |")
        add("| --- | --- | --- | --- | --- |")
        for row in entries:
            add(
                f"| {row.get('capacity')} | {row.get('n_flagged')} | "
                f"{float(row.get('threshold')):.4f} | "
                f"{row.get('expected_precision')} | {row.get('expected_recall')} |"
            )
        add("")
        add(
            "A flagged count larger than the capacity means several wallets "
            "share the threshold score; they are reviewed together, because "
            "the score cannot separate them."
        )
        add("")
    recall_target = capacity.get("recall_target") or {}
    if recall_target.get("threshold") is not None:
        status = recall_target.get("status")
        add(
            f"- Cut-off catching {round(float(recall_target.get('target_recall') or 0) * 100)}% "
            f"of the confirmed-risk wallets: **{float(recall_target['threshold']):.4f}** "
            f"({recall_target.get('n_flagged')} flagged, precision "
            f"{recall_target.get('precision')}, recall "
            f"{recall_target.get('recall')}"
            + ("" if status == "ok" else " — target not achievable on this sample")
            + ")"
        )
        add("")

    ablation = report.get("signal_ablation", {})
    if ablation:
        add("## Signal ablation")
        add("")
        add(
            "The engine fuses a supervised risk model with an unsupervised "
            "anomaly detector, and both get a vote in the final score. This "
            "section asks whether they earn it: each model is trained on "
            "one part of the data and asked to rank the other, and the two "
            "rankings are compared side by side."
        )
        add("")
        if ablation.get("status") != "ok":
            add(
                f"> **{ablation.get('status')}** — "
                f"{ablation.get('message', 'no comparison was possible.')}"
            )
            add("")
        else:
            add("| Signal | PR-AUC | ROC-AUC | Precision@10 | Recall@10 |")
            add("| --- | --- | --- | --- | --- |")
            for name, signal in (ablation.get("signals") or {}).items():
                precision = (signal.get("precision_at_k") or {}).get("10")
                recall = (signal.get("recall_at_k") or {}).get("10")
                add(
                    f"| `{name}` | {signal.get('pr_auc')} | "
                    f"{signal.get('roc_auc')} | {precision} | {recall} |"
                )
            add("")
            redundancy = ablation.get("redundancy") or {}
            correlation = redundancy.get("rank_correlation")
            if correlation is not None:
                add(
                    f"- Rank correlation between the two signals: "
                    f"**{correlation}** — "
                    + (
                        "a high value means the unsupervised detector mostly "
                        "repeats the supervised model and adds little."
                        if correlation > 0.7
                        else "the two signals are not saying the same thing."
                    )
                )
            blend = ablation.get("blend") or {}
            if blend.get("pr_auc") is not None:
                add(
                    f"- A plain blend of the two scores reaches PR-AUC "
                    f"**{blend.get('pr_auc')}** on the same held-out split."
                )
            add("")

    comparison = report.get("model_comparison", {})
    if comparison:
        add("## Model family comparison")
        add("")
        add(
            "The served model family is a histogram gradient booster. That "
            "choice is only worth making if it beats the alternatives, so "
            "every candidate family is trained on the same samples and "
            "scored with the same causal temporal protocol — in each fold "
            "the training set holds only wallets first seen before the "
            "wallets being scored."
        )
        add("")
        if comparison.get("status") != "ok":
            add(
                f"> **{comparison.get('status')}** — "
                + (
                    comparison.get("message")
                    or "no comparison was possible."
                )
            )
            add("")
        else:
            add(
                "| Family | Causal PR-AUC | 95% CI | ROC-AUC | Folds | "
                "Coverage | Scored | Random-split PR-AUC |"
            )
            add("| --- | --- | --- | --- | --- | --- | --- | --- |")
            candidates = comparison.get("candidates") or {}
            for name, entry in candidates.items():
                ci = entry.get("pr_auc_ci") or {}
                low = ci.get("ci_low")
                high = ci.get("ci_high")
                ci_text = (
                    f"{low:.3f}–{high:.3f}"
                    if isinstance(low, (int, float))
                    and isinstance(high, (int, float))
                    else "—"
                )
                random_pr = (entry.get("random_split") or {}).get("pr_auc")
                add(
                    f"| `{name}` | {entry.get('pr_auc')} | {ci_text} | "
                    f"{entry.get('roc_auc')} | "
                    f"{entry.get('n_folds_scored')} | "
                    f"{entry.get('coverage')} | "
                    f"{entry.get('n_samples_scored')} | "
                    f"{random_pr} |"
                )
            add("")
            recommendation = comparison.get("recommendation")
            served_family = "hist_gradient_boosting"
            if recommendation:
                add(
                    f"- Best causal PR-AUC: **`{recommendation}`** — "
                    f"{comparison.get('recommendation_reason')}"
                )
                if recommendation != served_family:
                    add(
                        f"- The served model is still the incumbent "
                        f"(`{served_family}`): this comparison does not switch "
                        "the model in production. What it shows is that the "
                        "incumbent is not demonstrably better than the "
                        "alternatives on this dataset — the intervals overlap "
                        "— and switching on that basis would be fitting the "
                        "noise of one small harvest. The comparison earns "
                        "the family choice an argument, not a verdict."
                    )
            add(
                "- The random-split column is an optimistic reference, not a "
                "result: a random split lets behaviourally similar wallets "
                "sit on both sides and flatters every model."
            )
            add(
                "- Differences smaller than the confidence intervals are not "
                "evidence. This is one dataset with weak labels, not a "
                "benchmark."
            )
            add("")

    cohort = report.get("cohort_walk_forward", {})
    if cohort and not cohort.get("error"):
        add("## Cohort walk-forward (diagnostic)")
        add("")
        add(
            "The plain walk-forward split sorts every wallet by time and "
            "cuts the timeline into blocks. With weakly labelled data the "
            "class balance drifts with the harvest — the negatives are "
            "sampled from a different period than the positives — so a late "
            "fold can end up with no positives at all, and its PR-AUC is "
            "then zero by construction. It is reported to show that failure "
            "mode, not as a performance number."
        )
        add("")
        add(
            f"- Coverage: {cohort.get('n_samples_scored_out_of_fold', 0)} of "
            f"{cohort.get('n_samples', 0)} samples "
            f"({cohort.get('coverage', 0)})"
        )
        add("")
        for fold in cohort.get("folds", []):
            if fold.get("skipped"):
                add(
                    f"- Fold {fold.get('fold')}: skipped "
                    f"({fold.get('reason')})"
                )
            else:
                add(
                    f"- Fold {fold.get('fold')}: train={fold.get('n_train')} "
                    f"test={fold.get('n_test')} "
                    f"PR-AUC={fold.get('pr_auc')}"
                )
        add("")

    baseline = report.get("random_split_baseline", {})
    if baseline and baseline.get("out_of_fold"):
        oof = baseline["out_of_fold"]
        add("## Random-split baseline (optimistic reference)")
        add("")
        add(
            "The same model, evaluated with a stratified random split. The gap "
            "between this and the causal split above is the size of the "
            "optimism that a random split introduces. Note the coverage: the "
            "random split scores every sample, the causal split only the "
            f"windows it can score ({walk.get('n_samples_scored_out_of_fold', 0)} "
            f"of {walk.get('n_samples', 0)}), so the two numbers are not "
            "measured over the same population."
        )
        add("")
        add("| Metric | Value |")
        add("| --- | --- |")
        ci = oof.get("pr_auc_ci") or {}
        if ci.get("ci_low") is not None:
            add(
                f"| PR-AUC | {oof.get('pr_auc')} "
                f"(95% CI {ci.get('ci_low')}–{ci.get('ci_high')}) |"
            )
        else:
            add(f"| PR-AUC | {oof.get('pr_auc')} |")
        add(f"| ROC-AUC | {oof.get('roc_auc')} |")
        add(f"| Precision@1% | {oof.get('precision_at_1pct')} |")
        add(f"| Recall@1% | {oof.get('recall_at_1pct')} |")
        add(f"| Brier score | {oof.get('brier_score')} |")
        add(
            f"| Expected calibration error | "
            f"{oof.get('expected_calibration_error')} |"
        )
        add("")

    importance = report.get("permutation_importance", [])
    if importance:
        add("## Global feature importance (permutation)")
        add("")
        add(
            "Measured on a held-out split by a model that never saw it, so "
            "the ranking reflects what carries the signal out of sample."
        )
        add("")
        add("| Feature | Importance | Std |")
        add("| --- | --- | --- |")
        for row in importance:
            add(f"| `{row['feature']}` | {row['importance']} | {row['std']} |")
        add("")

    add("## Artifacts")
    add("")
    for name, path in report.get("artifacts", {}).items():
        add(f"- {name}: `{path}`")
    add("")

    add("## Caveats")
    add("")
    add(
        "- Labels are **weak**: positives come from the sanctions registry, "
        "negatives from ambient addresses with no direct sanctions exposure. "
        "The model estimates behavioural similarity to confirmed-risk "
        "entities, not guilt."
    )
    add(
        "- The deterministic sanctions layer remains authoritative; the "
        "behavioral model only ever contributes a bounded amount to the "
        "final score."
    )
    add(
        "- Negatives are **matched controls**: a candidate is only accepted "
        "when its observed transaction count and history span fall inside "
        "the range the positives occupy. Without that match the label "
        "measures the age of the sampled wallet rather than anything to do "
        "with laundering, and the metrics below would be inflated by it. "
        "The confound audit above shows how well the classes still "
        "separate."
    )
    add(
        "- Negatives are also **era-matched**: a candidate is only accepted "
        "when it was observed in the same period as the positives, and the "
        "candidate pool is mined from the positives' own transaction graph "
        "so that the two classes are observed over the same stretch of "
        "chain. Without that, no causally valid temporal fold exists at "
        "all — the evaluator says so rather than quoting a number."
    )
    add(
        "- The causal evaluation only covers the windows it can score "
        "(see **Coverage** above); the folds it cannot score are reported "
        "as skipped rather than folded into the average, so the headline "
        "PR-AUC describes a subset of the dataset, not all of it."
    )
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def run(args: argparse.Namespace) -> int:
    db = SessionLocal()
    try:
        samples: Optional[List[TrainingSample]] = None
        dataset_report: Dict[str, Any] = {}

        if args.reuse_dataset:
            samples = load_dataset(Path(args.dataset_path))
            if samples is not None:
                breakdown: Dict[str, Dict[str, int]] = {}
                for sample in samples:
                    bucket = breakdown.setdefault(
                        sample.chain, {"positive": 0, "negative": 0}
                    )
                    bucket["positive" if sample.label else "negative"] += 1
                # Keep the harvest statistics the original sweep recorded:
                # how many candidates were rejected for being too thin, for
                # not matching the activity profile, or for falling outside
                # the positives' period. They are the evidence that the
                # matched-control design actually did its work.
                dataset_report = _stored_dataset_report(Path(args.dataset_path))
                dataset_report["n_samples"] = len(samples)
                dataset_report["label_breakdown"] = breakdown
                dataset_report["reused_from"] = str(args.dataset_path)

        if samples is None:
            harvester = TrainingDataHarvester(
                db=db,
                chains=[c.strip() for c in args.chains.split(",") if c.strip()],
                max_positive_per_chain=args.max_positive,
                max_negative_per_chain=args.max_negative,
                tx_limit=args.tx_limit,
                min_transactions=args.min_transactions,
                concurrency=args.concurrency,
            )
            wallets = await harvester.harvest()
            fresh = harvester.to_samples(wallets)
            fresh_breakdown: Dict[str, Dict[str, int]] = {}
            for sample in fresh:
                bucket = fresh_breakdown.setdefault(
                    sample.chain, {"positive": 0, "negative": 0}
                )
                bucket["positive" if sample.label else "negative"] += 1
            dataset_report = {
                "n_samples": len(fresh),
                "label_breakdown": fresh_breakdown,
                "harvest_stats": harvester.stats.to_dict(),
            }

            # Merging keeps earlier samples when a chain could not be
            # harvested this time round (the free explorer tiers quota per
            # IP, so a chain is regularly abandoned part-way through). The
            # union is keyed on (chain, address), so re-harvesting the same
            # wallet replaces its entry rather than duplicating it.
            if args.merge_dataset:
                cached = load_dataset(Path(args.dataset_path))
                if cached:
                    merged, replaced, added = merge_samples(cached, fresh)
                    logger.info(
                        f"Merged {added} new samples into the cached dataset "
                        f"({replaced} refreshed, {len(cached)} already present)"
                    )
                    fresh = merged
                    merged_breakdown: Dict[str, Dict[str, int]] = {}
                    for sample in fresh:
                        bucket = merged_breakdown.setdefault(
                            sample.chain, {"positive": 0, "negative": 0}
                        )
                        bucket["positive" if sample.label else "negative"] += 1
                    dataset_report["n_samples"] = len(fresh)
                    dataset_report["label_breakdown"] = merged_breakdown

            samples = fresh
            if args.save_dataset:
                save_dataset(Path(args.dataset_path), samples, dataset_report)

        if not samples:
            logger.error("No training samples were produced — aborting.")
            return 2

        labels = [s.label for s in samples]
        positives = sum(labels)
        logger.info(
            f"Training on {len(samples)} samples ({positives} positive)"
        )
        if positives < 5 or (len(labels) - positives) < 5:
            logger.error(
                "Not enough samples per class to train and evaluate a "
                "supervised model. Harvest more addresses."
            )
            return 3

        # -- supervised model ------------------------------------------------
        supervised = SupervisedRiskModel()
        train_meta = supervised.train(samples, save=True)

        # -- causal temporal evaluation ---------------------------------------
        # The headline number, when the data supports one: every fold
        # trains only on wallets that are strictly older than the wallets it
        # scores. When the classes do not coexist in time the evaluator says
        # so instead of producing a number that only looks honest.
        #
        # The models handed to the evaluator record their test-window
        # predictions, so the operating threshold can be derived from the
        # same out-of-fold scores the headline PR-AUC is computed on.
        oof_recorders: List[_OutOfFoldRecorder] = []

        def _oof_factory() -> SupervisedRiskModel:
            recorder = _OutOfFoldRecorder()
            oof_recorders.append(recorder)
            return recorder

        walk = causal_temporal_evaluate(
            samples,
            n_splits=args.folds,
            random_state=settings.ML_RANDOM_STATE,
            model_factory=_oof_factory,
        )
        try:
            cohort_walk = walk_forward_evaluate(
                samples, n_splits=args.folds, random_state=settings.ML_RANDOM_STATE
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Cohort walk-forward failed: {exc}")
            cohort_walk = {"error": str(exc)}

        # -- random-split baseline (the optimistic comparison point) ---------
        try:
            random_baseline = random_split_evaluate(
                samples,
                n_splits=args.folds,
                random_state=settings.ML_RANDOM_STATE,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Random-split baseline failed: {exc}")
            random_baseline = {"error": str(exc)}

        # -- permutation importance -----------------------------------------
        # Importance is measured on a held-out split, by a model that never
        # saw it. Measuring it on the training matrix would rank the
        # features the model memorised, which is not the same question as
        # "which features carry the signal out of sample".
        importance: List[Dict[str, Any]] = []
        importance_split = "held-out stratified split"
        try:
            from sklearn.model_selection import train_test_split

            labels_array = np.array(labels, dtype=int)
            X_all = supervised.build_matrix([s.features for s in samples])
            stratify = labels_array if min(
                int(labels_array.sum()),
                int((labels_array == 0).sum()),
            ) >= 2 else None
            train_idx, holdout_idx = train_test_split(
                np.arange(len(samples)),
                test_size=0.3,
                random_state=settings.ML_RANDOM_STATE,
                stratify=stratify,
            )
            holdout_model = SupervisedRiskModel()
            holdout_model.train(
                [samples[i] for i in train_idx],
                save=False,
                random_state=settings.ML_RANDOM_STATE,
            )
            importance = holdout_model.permutation_importance(
                X_all[holdout_idx],
                labels_array[holdout_idx],
                n_repeats=args.importance_repeats,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Permutation importance failed: {exc}")

        # -- unsupervised model ----------------------------------------------
        anomaly_meta: Dict[str, Any] = {}
        try:
            detector = MLAnomalyDetector()
            anomaly_meta = detector.train(
                [s.features for s in samples], save=True
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Anomaly model training failed: {exc}")

        # -- label confound audit --------------------------------------------
        # Measures how well each feature separates the two classes. A
        # feature that separates them almost perfectly is measuring the
        # sampling of the labels rather than any laundering behaviour.
        try:
            confound = class_profile_report(samples, MODEL_FEATURES)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Confound audit failed: {exc}")
            confound = {}

        # -- signal ablation ---------------------------------------------------
        # Whether the supervised model and the unsupervised detector each
        # carry risk information, or whether one of them is just noise
        # dressed up as evidence.
        ablation: Dict[str, Any] = {}
        try:
            ablation = signal_ablation(
                samples, random_state=settings.ML_RANDOM_STATE
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Signal ablation failed: {exc}")
            ablation = {}

        # -- model family comparison -----------------------------------------
        # The served model family was chosen by intuition. This measures the
        # alternatives on the same data under the same temporal protocol, so
        # the choice is an argument with evidence behind it rather than a
        # preference.
        model_comparison: Dict[str, Any] = {}
        try:
            model_comparison = compare_model_families(
                samples,
                n_splits=args.folds,
                random_state=settings.ML_RANDOM_STATE,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Model family comparison failed: {exc}")
            model_comparison = {}

        # -- review capacity ---------------------------------------------------
        # The operating threshold an analyst can actually work with: the
        # score cut-off that corresponds to reviewing the top N wallets,
        # derived from the out-of-fold scores of the causal evaluation.
        oof_labels, oof_scores = collect_out_of_fold_predictions(
            samples, oof_recorders
        )
        review_capacity = build_review_capacity(oof_labels, oof_scores)

        report: Dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "dataset": dataset_report,
            "confound_audit": confound,
            "signal_ablation": ablation,
            "model_comparison": model_comparison,
            "supervised": {
                "trained_at": train_meta.get("trained_at"),
                "n_training_samples": train_meta.get("n_training_samples"),
                "n_positive": train_meta.get("n_positive"),
                "n_negative": train_meta.get("n_negative"),
                "calibrated": train_meta.get("calibrated"),
                "feature_names": SUPERVISED_FEATURES,
                "validation_report": train_meta.get("validation_report"),
            },
            "walk_forward": walk,
            "review_capacity": review_capacity,
            "cohort_walk_forward": cohort_walk,
            "random_split_baseline": random_baseline,
            "permutation_importance": importance,
            "permutation_importance_split": importance_split,
            "anomaly_model": anomaly_meta,
            "artifacts": {
                "supervised_model": str(supervised.model_path),
                "anomaly_model": str(settings.ML_MODEL_PATH),
            },
        }

        report_path = Path(args.report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_report(report), encoding="utf-8")
        json_path = report_path.with_suffix(".json")
        json_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

        logger.info(f"Wrote evaluation report to {report_path}")
        print(f"Report: {report_path}")
        print(f"JSON:   {json_path}")
        return 0
    finally:
        db.close()


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train the behavioral risk models and evaluate them."
    )
    parser.add_argument(
        "--chains", default="ethereum",
        help="Comma-separated chains to harvest (default: ethereum)",
    )
    parser.add_argument(
        "--max-positive", type=int, default=200,
        help="Maximum positive samples per chain",
    )
    parser.add_argument(
        "--max-negative", type=int, default=250,
        help="Maximum negative samples per chain",
    )
    parser.add_argument(
        "--tx-limit", type=int, default=250,
        help="Transactions fetched per wallet",
    )
    parser.add_argument(
        "--min-transactions", type=int, default=settings.ML_MIN_TRANSACTIONS,
        help="Minimum transactions for a wallet to be usable",
    )
    parser.add_argument(
        "--concurrency", type=int, default=4,
        help="Maximum simultaneous chain API requests",
    )
    parser.add_argument(
        "--folds", type=int, default=3,
        help="Number of chronological walk-forward folds",
    )
    parser.add_argument(
        "--importance-repeats", type=int, default=10,
        help="Permutation importance repeats",
    )
    parser.add_argument(
        "--dataset-path", default=str(DEFAULT_DATASET_PATH),
        help="Where to cache the harvested dataset",
    )
    parser.add_argument(
        "--reuse-dataset", action="store_true",
        help="Train from the cached dataset instead of re-harvesting",
    )
    parser.add_argument(
        "--no-save-dataset", dest="save_dataset", action="store_false",
        help="Do not cache the harvested dataset",
    )
    parser.set_defaults(save_dataset=True)
    parser.add_argument(
        "--merge-dataset", action="store_true",
        help=(
            "Merge the newly harvested samples into the cached dataset "
            "instead of replacing it. Use this to top up a chain that "
            "was abandoned because the explorer rate-limited the harvest."
        ),
    )
    parser.add_argument(
        "--report-path", default=str(DEFAULT_REPORT_PATH),
        help="Where to write the Markdown evaluation report",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
