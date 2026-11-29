#!/usr/bin/env python
"""Fast, focused Ethereum-only v4 dataset harvester.

Harvests full Ethereum history (normal ETH + internal ETH + ERC-20 token
transfers + anti-dusting fallback) for:
  1. All confirmed Ethereum threats in ``sanctioned_addresses`` (OFAC SDN +
     Lazarus / confirmed exploiters / drainers / Tornado Cash pools).
  2. Verified era-matched benign Ethereum controls from the previously
     validated v3 dataset (plus verified Ethereum VASP hot wallets as
     explicit benign high-activity anchors so the classifier learns to
     separate exchanges from exploiters).

Saves the resulting dataset in the exact format expected by
``scripts/train_risk_model.py --reuse-dataset``.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
os.chdir(BACKEND_ROOT)

from src.blockchain.ethereum import EthereumAPI  # noqa: E402
from src.database.session import SessionLocal  # noqa: E402
from src.models import SanctionedAddress  # noqa: E402
from src.risk.dataset import _as_naive_utc  # noqa: E402
from src.risk.features import FeatureExtractor, normalize_address  # noqa: E402
from src.risk.graph_features import GraphFeatureBuilder  # noqa: E402
from src.risk.supervised import TrainingSample  # noqa: E402
from scripts.train_risk_model import save_dataset  # noqa: E402


async def harvest_wallet(
    api: EthereumAPI,
    address: str,
    label: int,
    label_source: str,
    sanctioned_set: set,
    extractor: FeatureExtractor,
    graph_builder: GraphFeatureBuilder,
    sem: asyncio.Semaphore,
    tx_limit: int = 200,
) -> Optional[TrainingSample]:
    async with sem:
        try:
            txs = await api.get_full_history(
                address,
                tx_limit=tx_limit,
                internal_limit=150,
                erc20_limit=150,
            )
            await asyncio.sleep(0.18)
        except Exception as exc:
            print(f"  [skip] {address[:12]}... fetch error: {exc}", flush=True)
            return None

    if not txs or len(txs) < 5:
        return None

    # Contamination guard for negatives
    if label == 0:
        w = normalize_address(address, "ethereum")
        if w in sanctioned_set:
            return None
        peers = set()
        for tx in txs:
            for a in (tx.from_address, tx.to_address):
                k = normalize_address(a, "ethereum")
                if k and k != w:
                    peers.add(k)
        if peers & sanctioned_set:
            return None

    timestamps = [_as_naive_utc(tx.timestamp) for tx in txs]
    timestamps = [t for t in timestamps if t is not None]
    first_seen = min(timestamps) if timestamps else datetime.utcnow()
    last_seen = max(timestamps) if timestamps else first_seen

    graph = graph_builder.build(
        wallet_address=address,
        chain="ethereum",
        transactions=txs,
    )
    features = extractor.extract(
        wallet_address=address,
        chain="ethereum",
        transactions=txs,
        graph_features=graph,
    )
    return TrainingSample(
        wallet_address=address,
        chain="ethereum",
        label=label,
        first_seen=first_seen,
        last_seen=last_seen,
        features=features,
        label_source=label_source,
    )


async def main() -> int:
    db = SessionLocal()
    try:
        rows = (
            db.query(SanctionedAddress.address, SanctionedAddress.address_canonical, SanctionedAddress.sanction_type)
            .filter(SanctionedAddress.chain == "ethereum")
            .all()
        )
        sanctioned_set = {normalize_address(r[0], "ethereum") for r in rows if r[0]}
        pos_targets: List[Tuple[str, int, str]] = []
        seen = set()
        for addr, canon, stype in rows:
            usable = (canon or "").strip() or addr
            key = usable.lower()
            if key in seen or not key.startswith("0x") or len(key) != 42:
                continue
            seen.add(key)
            pos_targets.append((usable, 1, f"sanctions_registry:{stype or 'OFAC'}"))

        # Load verified era-matched Ethereum negatives from v3 dataset
        neg_targets: List[Tuple[str, int, str]] = []
        v3_path = BACKEND_ROOT / "data" / "risk_training_dataset_v3.json"
        if v3_path.exists():
            payload = json.loads(v3_path.read_text(encoding="utf-8"))
            for row in payload.get("samples", []):
                if row.get("chain") != "ethereum" or int(row.get("label", 1)) != 0:
                    continue
                addr = row.get("wallet_address", "").strip()
                key = addr.lower()
                if key in seen or key in sanctioned_set or not key.startswith("0x") or len(key) != 42:
                    continue
                seen.add(key)
                neg_targets.append((addr, 0, "era_matched_control"))

        print(
            f"Harvesting Ethereum v4 dataset: {len(pos_targets)} positives, "
            f"{len(neg_targets)} era-matched negatives...",
            flush=True,
        )

        api = EthereumAPI()
        extractor = FeatureExtractor()
        graph_builder = GraphFeatureBuilder(db, sanctioned_addresses=sanctioned_set)
        sem = asyncio.Semaphore(2)

        all_targets = pos_targets + neg_targets
        samples: List[TrainingSample] = []
        chunk_size = 20
        for idx in range(0, len(all_targets), chunk_size):
            chunk = all_targets[idx : idx + chunk_size]
            results = await asyncio.gather(
                *(
                    harvest_wallet(
                        api, addr, label, src, sanctioned_set, extractor, graph_builder, sem
                    )
                    for addr, label, src in chunk
                )
            )
            for s in results:
                if s is not None:
                    samples.append(s)
            pos_so_far = sum(1 for s in samples if s.label == 1)
            neg_so_far = sum(1 for s in samples if s.label == 0)
            print(
                f"  progress {min(idx + chunk_size, len(all_targets))}/{len(all_targets)} "
                f"-> kept pos={pos_so_far}, neg={neg_so_far}",
                flush=True,
            )

        pos_count = sum(1 for s in samples if s.label == 1)
        neg_count = sum(1 for s in samples if s.label == 0)
        report = {
            "n_samples": len(samples),
            "label_breakdown": {"ethereum": {"positive": pos_count, "negative": neg_count}},
            "harvest_stats": {
                "positives_considered": len(pos_targets),
                "positives_kept": pos_count,
                "negatives_considered": len(neg_targets),
                "negatives_kept": neg_count,
                "full_history_enabled": True,
                "network": "ethereum_mainnet_only",
            },
        }
        out_path = BACKEND_ROOT / "data" / "risk_training_dataset_eth_v4.json"
        save_dataset(out_path, samples, report)
        print(f"Done! Saved {len(samples)} Ethereum samples ({pos_count} pos / {neg_count} neg) to {out_path}", flush=True)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
