"""Deterministic synthetic wallet histories.

Used for development and testing only: the training pipeline
(``scripts/train_risk_model.py``) must be run against *real* harvested
chain data, never against this module. Synthetic data proves that the
pipeline is wired correctly; it says nothing about real-world accuracy.

The generator produces two populations:

``normal``
    Ordinary wallets: a handful of transfers spread over weeks, varied
    amounts, a couple of recurring counterparties.

``anomalous``
    Behaviours typical of a laundering pipeline: many transactions inside a
    short window, bursty clustering, a high share of value forwarded
    immediately, and repeated near-identical amounts (structuring).

Both are generated from a seeded ``random.Random`` so that a given seed
always yields the same dataset.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import List, Tuple

from src.blockchain.base import Transaction

__all__ = ["generate_dataset"]

_EPOCH = datetime(2026, 1, 1, 12, 0, 0)


def _hex_address(rng: random.Random, tag: str) -> str:
    """A deterministic, well-formed EVM-style address."""
    body = "".join(rng.choice("0123456789abcdef") for _ in range(40))
    return f"0x{body}"


def _tx(
    rng: random.Random,
    wallet: str,
    counterparty: str,
    value: float,
    when: datetime,
    index: int,
) -> Transaction:
    return Transaction(
        tx_hash=f"0x{index:064x}",
        from_address=wallet,
        to_address=counterparty,
        value=value,
        timestamp=when,
        block_number=1_000_000 + index,
        fee=round(rng.uniform(0.0001, 0.01), 8),
        confirmations=12,
        status="confirmed",
        asset="ETH",
    )


def _normal_wallet(rng: random.Random, index: int) -> List[Transaction]:
    """An ordinary wallet: few, spread-out transfers."""
    wallet = _hex_address(rng, f"normal-wallet-{index}")
    counterparties = [
        _hex_address(rng, f"normal-cp-{index}-{k}") for k in range(rng.randint(2, 5))
    ]
    txs: List[Transaction] = []
    now = _EPOCH
    for i in range(rng.randint(8, 30)):
        now = now + timedelta(
            days=rng.randint(1, 12), hours=rng.randint(0, 23)
        )
        if rng.random() < 0.5:
            counterparty = rng.choice(counterparties)
            value = round(rng.uniform(0.01, 4.0), 6)
        else:
            counterparty = rng.choice(counterparties)
            value = round(rng.uniform(0.005, 1.5), 6)
        txs.append(_tx(rng, wallet, counterparty, value, now, index * 1000 + i))
    return txs


def _anomalous_wallet(rng: random.Random, index: int) -> Tuple[str, List[Transaction]]:
    """A laundering-like wallet: bursty, high-velocity, pass-through.

    Returns the wallet's own address together with its transaction history.
    The address must be the wallet itself (not one of its counterparties),
    because the caller labels the sample with it and the feature extractor
    derives direction/flow features relative to it.
    """
    wallet = _hex_address(rng, f"anomalous-wallet-{index}")
    upstream = [
        _hex_address(rng, f"anomalous-in-{index}-{k}") for k in range(rng.randint(3, 6))
    ]
    downstream = [
        _hex_address(rng, f"anomalous-out-{index}-{k}") for k in range(rng.randint(2, 5))
    ]

    txs: List[Transaction] = []
    now = _EPOCH
    counter = index * 1000

    # Phase 1 — a burst of near-identical inbound amounts (structuring).
    for _ in range(rng.randint(12, 25)):
        now = now + timedelta(seconds=rng.randint(5, 240))
        value = round(rng.uniform(0.9, 1.1), 6)
        txs.append(
            _tx(rng, rng.choice(upstream), wallet, value, now, counter)
        )
        counter += 1

    # Phase 2 — the same value forwarded on within minutes (pass-through).
    for _ in range(rng.randint(10, 20)):
        now = now + timedelta(seconds=rng.randint(30, 600))
        value = round(rng.uniform(0.9, 1.1), 6)
        txs.append(
            _tx(rng, wallet, rng.choice(downstream), value, now, counter)
        )
        counter += 1

    return wallet, txs


def generate_dataset(
    n_normal: int = 50,
    n_anomalous: int = 5,
    seed: int = 42,
) -> List[Tuple[str, str, List[Transaction]]]:
    """Generate a synthetic dataset.

    Args:
        n_normal: Number of ordinary wallets.
        n_anomalous: Number of anomalous wallets.
        seed: Seed for the deterministic generator.

    Returns:
        A list of ``(wallet_address, kind, transactions)`` tuples where
        ``kind`` is ``"normal"`` or ``"anomalous"``. ``wallet_address`` is
        always the *subject* of ``transactions`` (the wallet itself, never
        one of its counterparties), so downstream feature extraction
        describes the right entity.
    """
    rng = random.Random(seed)
    dataset: List[Tuple[str, str, List[Transaction]]] = []

    for i in range(int(n_normal)):
        txs = _normal_wallet(rng, i)
        if txs:
            # Every normal transaction is sent by the wallet itself.
            dataset.append((txs[0].from_address, "normal", txs))

    for i in range(int(n_anomalous)):
        wallet, txs = _anomalous_wallet(rng, i)
        if txs:
            dataset.append((wallet, "anomalous", txs))

    return dataset
