"""Model card for the behavioural risk model.

Every score the engine returns has to be defensible to an analyst who
does not trust it. The first three questions asked about a number are
always the same: how old is the model, what was it trained on, and what
does it *not* know? Answering them in prose — in a wiki page nobody
opens — is not the same as answering them next to the score.

This module builds that answer as data: a small, JSON-serialisable
description of the model that produced a score, including the limitations
that follow from how the labels were constructed. The limitations are not
boilerplate. They are the specific things this model cannot do, derived
from the training metadata rather than written down once and forgotten:

* the label is a **weak proxy** — presence in a sanctions registry — so
  the score is a statement about behavioural similarity to confirmed-risk
  entities, never a determination of guilt;
* the training population is small and weakly labelled, so the reported
  metrics carry a wide confidence interval;
* the score is only as good as the wallet history behind it, and wallets
  with a handful of transactions are scored with limited evidence.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

__all__ = [
    "LABEL_DEFINITION",
    "build_model_card",
    "model_card_summary",
]

LABEL_DEFINITION = (
    "Behavioural similarity to confirmed-risk entities. The positive label "
    "is presence in a sanctions registry and the negative label is an "
    "ambient, activity-matched control wallet; this is a proxy, not a "
    "determination of guilt."
)


def build_model_card(
    metadata: Optional[Dict[str, Any]] = None,
    limitations: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build the model card for a supervised risk model.

    Args:
        metadata: The model's ``metadata`` property (see
            :class:`src.risk.supervised.SupervisedRiskModel`). ``None``
            means no model is loaded.
        limitations: Extra limitation strings to add to the defaults.

    Returns:
        A JSON-serialisable dict describing the model, its training
        population, and its limitations.
    """
    metadata = metadata or {}
    n_samples = int(metadata.get("n_training_samples", 0) or 0)
    class_counts = metadata.get("class_counts") or {}

    known_limitations = [
        "The label is weak: it is a sanctions-registry proxy, so the score "
        "measures similarity to confirmed-risk entities and never establishes "
        "that a wallet is involved in laundering.",
        "Training data is small and weakly labelled, so the evaluation "
        "numbers come with a wide confidence interval and the causal "
        "temporal evaluation covers only part of the dataset.",
        "A wallet's score is only as good as its history. Wallets below the "
        "minimum transaction count are scored with limited evidence and the "
        "score is reported as such rather than silently rounded up.",
    ]
    if not metadata:
        known_limitations.insert(
            0,
            "No trained model is loaded, so this score comes from the "
            "deterministic rules alone.",
        )
    if not metadata.get("calibrated"):
        known_limitations.append(
            "The model's probabilities are not calibrated, so they should be "
            "read as a ranking rather than as a probability."
        )
    if limitations:
        known_limitations.extend(str(item) for item in limitations)

    card: Dict[str, Any] = {
        "model": "supervised_behavioural_risk",
        "available": bool(metadata),
        "trained_at": metadata.get("trained_at"),
        "n_training_samples": n_samples,
        "class_counts": class_counts,
        "calibrated": bool(metadata.get("calibrated", False)),
        "n_features": metadata.get("n_features", 0),
        "feature_names": list(metadata.get("feature_names", []) or []),
        "label_definition": LABEL_DEFINITION,
        "model_path": metadata.get("model_path"),
        "drift_monitorable": bool(metadata.get("has_score_reference", False)),
        "limitations": known_limitations,
    }
    return card


def model_card_summary(card: Dict[str, Any]) -> str:
    """One-line human-readable summary of a model card."""
    if not card.get("available"):
        return "No trained model — the score comes from the deterministic rules."
    return (
        f"Supervised risk model trained {card.get('trained_at')} on "
        f"{card.get('n_training_samples')} weakly labelled wallets "
        f"({len(card.get('feature_names', []) or [])} features"
        + (", calibrated" if card.get("calibrated") else ", uncalibrated")
        + ")."
    )
