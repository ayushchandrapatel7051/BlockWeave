#!/usr/bin/env python
"""Merge cached training datasets into one.

A harvest is usually run one chain at a time: the free explorer tiers
quota per IP, so a Bitcoin sweep and an Ethereum sweep are separate jobs
that can be run hours apart (or not at all, if one of them gets
rate-limited). The datasets they produce are cached separately, and the
model has to be trained on them together — otherwise the reported metrics
describe one chain while the served model is fitted on another.

This merges the cached datasets on ``(chain, address)``: a wallet present
in more than one file appears once, and the later file's features win
(a re-harvest of the same wallet has fresher data).

Usage:

    python scripts/merge_datasets.py \\
        --out data/risk_training_dataset_v4.json \\
        data/risk_training_dataset_v3.json data/risk_training_dataset_btc.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.train_risk_model import (  # noqa: E402
    load_dataset,
    merge_samples,
    save_dataset,
)
from src.utils.logger import logger  # noqa: E402


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge cached risk-training datasets into one."
    )
    parser.add_argument("inputs", nargs="+", help="Dataset JSON files to merge.")
    parser.add_argument(
        "--out",
        required=True,
        help="Where to write the merged dataset.",
    )
    return parser.parse_args(argv)


def _read_report(path: Path) -> Dict[str, Any]:
    """Read the stored harvest report out of a dataset file."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    report = payload.get("report")
    return report if isinstance(report, dict) else {}


def _merge_stats(reports: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Combine the harvest statistics of several harvests.

    Counters add up; the aborted-chain lists are unioned, because a chain
    that was abandoned in one sweep and completed in another still happened
    and is worth seeing in the record.
    """
    merged: Dict[str, Any] = {}
    for report in reports:
        stats = report.get("harvest_stats") or {}
        for key, value in stats.items():
            if isinstance(value, bool):
                merged[key] = merged.get(key, False) or value
            elif isinstance(value, (int, float)):
                merged[key] = merged.get(key, 0) + value
            elif isinstance(value, list):
                existing = merged.setdefault(key, [])
                for item in value:
                    if item not in existing:
                        existing.append(item)
            elif value is not None:
                merged.setdefault(key, value)
    return merged


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    paths = [Path(p) for p in args.inputs]

    merged_samples = None
    reports: List[Dict[str, Any]] = []
    for path in paths:
        samples = load_dataset(path)
        if not samples:
            print(f"Skipping {path} — no samples could be loaded from it.")
            continue
        reports.append(_read_report(path))
        if merged_samples is None:
            merged_samples = list(samples)
            continue
        merged_samples, replaced, added = merge_samples(merged_samples, samples)
        logger.info(
            f"Merged {path.name}: {added} added, {replaced} refreshed"
        )

    if not merged_samples:
        print("No datasets could be merged — nothing was written.")
        return 2

    breakdown: Dict[str, Dict[str, int]] = {}
    for sample in merged_samples:
        bucket = breakdown.setdefault(
            sample.chain, {"positive": 0, "negative": 0}
        )
        bucket["positive" if sample.label else "negative"] += 1

    report = {
        "n_samples": len(merged_samples),
        "label_breakdown": breakdown,
        "harvest_stats": _merge_stats(reports),
        "merged_from": [str(p) for p in paths],
    }
    save_dataset(Path(args.out), merged_samples, report)

    print(f"Merged {len(merged_samples)} samples into {args.out}")
    for chain, counts in breakdown.items():
        print(
            f"  {chain:<10} {counts['positive']} positive / "
            f"{counts['negative']} negative"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
