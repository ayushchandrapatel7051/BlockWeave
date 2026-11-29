"""Tests for the dataset merge script."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("/home/moon-knight/Projects/BlockWeave/BlockWeave/backend")))

from scripts.merge_datasets import _merge_stats, main
from scripts.train_risk_model import load_dataset, save_dataset
from src.risk.features import WalletFeatures
from src.risk.supervised import TrainingSample
from datetime import datetime


def _sample(chain, address, label):
    return TrainingSample(
        wallet_address=address,
        chain=chain,
        label=label,
        first_seen=datetime(2026, 1, 1),
        features=WalletFeatures(wallet_address=address, chain=chain),
        label_source="test",
    )


def _write_dataset(path, samples, stats):
    save_dataset(
        path,
        samples,
        {"n_samples": len(samples), "label_breakdown": {}, "harvest_stats": stats},
    )


def test_counters_add_up_across_harvests():
    merged = _merge_stats(
        [
            {"harvest_stats": {"negatives_kept": 10, "rate_limited": 0}},
            {"harvest_stats": {"negatives_kept": 5, "rate_limited": 3}},
        ]
    )
    assert merged["negatives_kept"] == 15
    assert merged["rate_limited"] == 3


def test_aborted_chains_are_unioned_not_summed():
    merged = _merge_stats(
        [
            {"harvest_stats": {"aborted_chains": ["ethereum"]}},
            {"harvest_stats": {"aborted_chains": ["ethereum", "bitcoin"]}},
        ]
    )
    assert merged["aborted_chains"] == ["ethereum", "bitcoin"]


def test_merging_two_datasets_unions_the_samples(tmp_path):
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    _write_dataset(first, [_sample("ethereum", "0xaaa", 1)], {"negatives_kept": 1})
    _write_dataset(second, [_sample("bitcoin", "1bbb", 0)], {"negatives_kept": 2})

    out = tmp_path / "merged.json"
    assert main([str(first), str(second), "--out", str(out)]) == 0

    merged = load_dataset(out)
    assert merged is not None
    assert len(merged) == 2
    assert {s.chain for s in merged} == {"ethereum", "bitcoin"}

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["report"]["n_samples"] == 2
    assert payload["report"]["harvest_stats"]["negatives_kept"] == 3


def test_a_wallet_present_twice_appears_once(tmp_path):
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    _write_dataset(first, [_sample("ethereum", "0xAAA", 1)], {})
    _write_dataset(second, [_sample("ethereum", "0xaaa", 0)], {})

    out = tmp_path / "merged.json"
    assert main([str(first), str(second), "--out", str(out)]) == 0

    merged = load_dataset(out)
    assert merged is not None
    assert len(merged) == 1
    # The later harvest wins: the label is refreshed.
    assert merged[0].label == 0
