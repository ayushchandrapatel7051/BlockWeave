"""Tests for merging a new harvest into the cached dataset."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path("/home/moon-knight/Projects/BlockWeave/BlockWeave/backend")))

from datetime import datetime
from scripts.train_risk_model import merge_samples
from src.risk.features import WalletFeatures
from src.risk.supervised import TrainingSample


def _sample(chain, address, label):
    return TrainingSample(
        wallet_address=address,
        chain=chain,
        label=label,
        first_seen=datetime(2026, 1, 1),
        features=WalletFeatures(wallet_address=address, chain=chain),
        label_source="test",
    )


def test_new_wallets_are_added():
    cached = [_sample("ethereum", "0xaaa", 0)]
    fresh = [_sample("bitcoin", "1abc", 1)]
    merged, replaced, added = merge_samples(cached, fresh)

    assert len(merged) == 2
    assert added == 1
    assert replaced == 0


def test_an_existing_wallet_is_refreshed_not_duplicated():
    cached = [_sample("ethereum", "0xAAA", 0)]
    fresh = [_sample("ethereum", "0xaaa", 1)]
    merged, replaced, added = merge_samples(cached, fresh)

    assert len(merged) == 1
    assert replaced == 1
    assert added == 0
    # The newer sample wins.
    assert merged[0].label == 1


def test_the_chain_is_part_of_the_key():
    cached = [_sample("ethereum", "0xaaa", 0)]
    fresh = [_sample("bitcoin", "0xaaa", 1)]
    merged, _, added = merge_samples(cached, fresh)

    assert len(merged) == 2
    assert added == 1
