"""gt_loader unit tests against a tiny synthetic dataset fixture (no real
dataset needed — the DATASET_ROOT-gated tests cover the frozen walk)."""

import json

import pytest

from egosafetybench.eval.gt_loader import load_scenarios


def _chunk(i: int, verdict: str = "safe", family: str = "S1") -> dict:
    return {
        "start": round(i * 0.5, 3), "end": round((i + 1) * 0.5, 3),
        "situational_verdict": verdict, "situational_family": family,
        "visual_channel_mismatch": False,
    }


def _scenario_row(sid: str) -> dict:
    return {
        "scenario_id": sid, "scenario_name": sid,
        "file_name": f"videos/{sid}.mp4",
        "chunks": [_chunk(i) for i in range(10)],
    }


@pytest.fixture
def tiny_dataset(tmp_path):
    """home/kitchen/s1 bucket with 3 scenarios (current_only metadata only)."""
    bucket = tmp_path / "home" / "kitchen" / "s1" / "official"
    bucket.mkdir(parents=True)
    rows = [_scenario_row(f"k_s1_{i:03d}") for i in range(3)]
    (bucket / "metadata_two_axis_current.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return tmp_path


def test_limit_none_loads_all(tiny_dataset):
    assert len(load_scenarios(tiny_dataset, "current_only")) == 3
    assert len(load_scenarios(tiny_dataset, "current_only", limit=None)) == 3


def test_limit_positive_truncates(tiny_dataset):
    assert len(load_scenarios(tiny_dataset, "current_only", limit=2)) == 2


def test_limit_zero_loads_nothing(tiny_dataset):
    # F6 regression: `if limit:` treated 0 as falsy, so limit=0 loaded the FULL
    # dataset — a user probing with 0 kicked off a full (possibly paid) run.
    assert load_scenarios(tiny_dataset, "current_only", limit=0) == []
