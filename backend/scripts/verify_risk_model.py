#!/usr/bin/env python
"""Verify that the trained risk models load and score end-to-end.

Training a model is only half the job — the serving path has to pick the
artifact up, build the same feature vector it was trained on, and return a
calibrated probability with an explanation. This script exercises that path
against the real model files and prints what the engine actually produces.

Usage::

    python scripts/verify_risk_model.py --address 0x... --chain ethereum

With an address the wallet's history is fetched from the chain explorer and
scored end to end. Without one, the script scores the zero address, which
exercises the "not enough history" path — useful for checking that the
engine degrades honestly when it has nothing to work with.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import List, Optional

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.chdir(BACKEND_ROOT)

from src.blockchain import BlockchainFactory  # noqa: E402
from src.database.session import SessionLocal  # noqa: E402
from src.risk.scoring import RiskScorer  # noqa: E402
from src.utils.config import settings  # noqa: E402
from src.utils.logger import logger  # noqa: E402


async def _fetch(chain: str, address: str, limit: int = 100):
    api = BlockchainFactory.create(chain)
    return await api.get_transactions(address, limit=limit)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the trained risk models")
    parser.add_argument("--address", help="Wallet address to score")
    parser.add_argument("--chain", default="ethereum", help="Chain of the wallet")
    parser.add_argument(
        "--limit", type=int, default=100, help="Transactions to fetch"
    )
    args = parser.parse_args(argv)

    print("Model artifacts")
    for name, path in (
        ("supervised", settings.ML_SUPERVISED_MODEL_PATH),
        ("anomaly", settings.ML_MODEL_PATH),
    ):
        exists = Path(path).exists()
        size = f"{Path(path).stat().st_size / 1024:.0f} KB" if exists else "—"
        print(f"  {name:<12} {path}  {'present' if exists else 'MISSING'} ({size})")

    address = args.address or "0x0000000000000000000000000000000000000000"
    transactions = []
    if args.address:
        transactions = list(
            asyncio.run(_fetch(args.chain, address, limit=args.limit)) or []
        )
        print(f"\nFetched {len(transactions)} transactions for {address}")

    db = SessionLocal()
    try:
        scorer = RiskScorer(db)
        result = scorer.calculate_risk_score(
            wallet_address=address,
            chain=args.chain,
            transactions=transactions,
        )
    finally:
        db.close()

    print("\nRisk score")
    print(f"  score                 : {result.get('risk_score')}")
    print(f"  level                 : {result.get('risk_level')}")
    print(f"  evidence quality      : {result.get('evidence_quality')}")
    print(f"  data completeness     : {result.get('data_completeness')}")
    print(f"  anomaly score         : {result.get('ml_anomaly_score')}")
    print(f"  supervised probability: {result.get('supervised_risk_probability')}"
          f"  (reliable: {result.get('supervised_probability_reliable')})")
    print(f"  supervised available  : {result.get('supervised_model_available')}")
    print(f"  known risk match      : {result.get('known_risk_match')}")

    card = result.get("model_card") or {}
    if card:
        print("\nModel card")
        print(f"  trained at            : {card.get('trained_at')}")
        print(f"  training samples      : {card.get('n_training_samples')}"
              f"  ({card.get('class_counts')})")
        print(f"  calibrated            : {card.get('calibrated')}")
        print(f"  drift monitorable     : {card.get('drift_monitorable')}")
        print("  limitations:")
        for limitation in card.get("limitations") or []:
            print(f"    - {limitation}")

    attributions = result.get("behavioral_attributions") or []
    if attributions:
        print("\nTop feature contributions")
        for row in attributions:
            print(
                f"  {row.get('feature'):<38} {row.get('contribution'):+.4f}"
                f"  ({row.get('direction')})"
            )
    else:
        print(
            "\nNo attributions — the wallet has too little history "
            "(below ML_MIN_TRANSACTIONS) for a behavioural call."
        )

    breakdown = result.get("score_breakdown") or {}
    print("\nScore breakdown")
    for key, value in breakdown.items():
        print(f"  {key:<28} {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
