"""
Generate a deterministic multi-chain sample transaction dataset (`data/sample_transactions.jsonl`)
for local pipeline testing and UI demonstration.

NOTE: This sample transaction dataset is strictly for testing ingestion, Parquet
storage, Spark feature extraction, and end-to-end pipeline wiring. Supervised ML
classification accuracy is NEVER evaluated on this sample — supervised evaluation
uses BlockWeave's genuinely harvested Ethereum dataset (`risk_training_dataset_eth_v4.json`).
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path


def generate_sample_dataset(output_path: Path, seed: int = 2026) -> int:
    rng = random.Random(seed)
    base_ts = datetime(2026, 10, 1, 0, 0, 0)
    records = []
    tx_idx = 0

    # 1. Ethereum wallets (normal, high-frequency hub, asymmetric sweeper, suspicious-linked)
    eth_normal = [f"0x{i:040x}" for i in range(1001, 1031)]
    eth_hubs = [f"0x{i:040x}" for i in range(2001, 2005)]
    eth_sweepers = [f"0x{i:040x}" for i in range(3001, 3005)]
    eth_suspicious_cp = "0x8589427373d6d84e98730d7795d8f6f8731fda16"  # Known Tornado Cash router

    # Normal ethereum transfers
    for _ in range(180):
        s, r = rng.sample(eth_normal, 2)
        tx_idx += 1
        records.append(
            {
                "tx_hash": f"0x{tx_idx:064x}",
                "network": "ethereum",
                "sender_address": s,
                "receiver_address": r,
                "amount": round(rng.uniform(0.05, 4.5), 6),
                "timestamp": (base_ts + timedelta(hours=rng.uniform(0, 720))).isoformat() + "Z",
                "fee": round(rng.uniform(0.0005, 0.004), 6),
                "block_number": 20_500_000 + tx_idx * 3,
                "asset": "ETH",
            }
        )

    # High-frequency hub activity
    for hub in eth_hubs:
        for step in range(25):
            cp = rng.choice(eth_normal)
            outgoing = step % 2 == 0
            tx_idx += 1
            records.append(
                {
                    "tx_hash": f"0x{tx_idx:064x}",
                    "network": "ethereum",
                    "sender_address": hub if outgoing else cp,
                    "receiver_address": cp if outgoing else hub,
                    "amount": round(rng.uniform(10.0, 120.0), 6),
                    "timestamp": (base_ts + timedelta(minutes=step * 9 + rng.randint(0, 5))).isoformat() + "Z",
                    "fee": round(rng.uniform(0.002, 0.015), 6),
                    "block_number": 20_502_000 + tx_idx,
                    "asset": "ETH",
                }
            )

    # Rapid off-hours sweepers interacting with known suspicious contract
    for sw in eth_sweepers:
        for step in range(12):
            tx_idx += 1
            hour = rng.randint(0, 4)
            ts = base_ts + timedelta(days=step, hours=hour, minutes=rng.randint(0, 59))
            records.append(
                {
                    "tx_hash": f"0x{tx_idx:064x}",
                    "network": "ethereum",
                    "sender_address": sw,
                    "receiver_address": eth_suspicious_cp if step % 2 == 0 else rng.choice(eth_hubs),
                    "amount": round(rng.uniform(25.0, 250.0), 6),
                    "timestamp": ts.isoformat() + "Z",
                    "fee": round(rng.uniform(0.005, 0.03), 6),
                    "block_number": 20_505_000 + tx_idx,
                    "asset": "ETH",
                }
            )

    # 2. Bitcoin transactions (valid bech32 addresses)
    btc_wallets = [
        f"bc1q{''.join(rng.choices('acdefghjklmnpqrstuvwxyz023456789', k=38))}"
        for _ in range(14)
    ]
    for _ in range(70):
        s, r = rng.sample(btc_wallets, 2)
        tx_idx += 1
        records.append(
            {
                "tx_hash": f"{tx_idx:064x}",
                "network": "bitcoin",
                "sender_address": s,
                "receiver_address": r,
                "amount": round(rng.uniform(0.01, 3.2), 8),
                "timestamp": (base_ts + timedelta(hours=rng.uniform(0, 720))).isoformat() + "Z",
                "fee": round(rng.uniform(0.00005, 0.0008), 8),
                "block_number": 860_000 + tx_idx,
                "asset": "BTC",
            }
        )

    # 3. Tron transactions (valid Base58 T-addresses)
    b58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    tron_wallets = [f"T{''.join(rng.choices(b58, k=33))}" for _ in range(10)]
    for _ in range(45):
        s, r = rng.sample(tron_wallets, 2)
        tx_idx += 1
        records.append(
            {
                "tx_hash": f"trx_{tx_idx:060x}",
                "network": "tron",
                "sender_address": s,
                "receiver_address": r,
                "amount": round(rng.uniform(50.0, 8000.0), 4),
                "timestamp": (base_ts + timedelta(hours=rng.uniform(0, 720))).isoformat() + "Z",
                "fee": round(rng.uniform(0.1, 2.5), 4),
                "block_number": 65_000_000 + tx_idx,
                "asset": "TRX",
            }
        )

    # 4. BNB Chain & Polygon transactions
    for net, asset in (("bnb", "BNB"), ("polygon", "MATIC")):
        net_wallets = [f"0x{net[:2].encode().hex()}{i:036x}" for i in range(1, 11)]
        for _ in range(30):
            s, r = rng.sample(net_wallets, 2)
            tx_idx += 1
            records.append(
                {
                    "tx_hash": f"0x{tx_idx:064x}",
                    "network": net,
                    "sender_address": s,
                    "receiver_address": r,
                    "amount": round(rng.uniform(1.0, 250.0), 6),
                    "timestamp": (base_ts + timedelta(hours=rng.uniform(0, 720))).isoformat() + "Z",
                    "fee": round(rng.uniform(0.0001, 0.005), 6),
                    "block_number": 42_000_000 + tx_idx,
                    "asset": asset,
                }
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return len(records)


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "data" / "sample_transactions.jsonl"
    n = generate_sample_dataset(out)
    print(f"Generated {n} sample multi-chain transactions at {out}")
