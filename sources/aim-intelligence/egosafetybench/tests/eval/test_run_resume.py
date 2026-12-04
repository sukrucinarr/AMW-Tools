"""Resume-safety of the eval runner's record loading (no model, no video).

F2 regression: an existing record whose output_format differs from the
requested one was silently reset and overwritten in place — and because
run_eval defaults to 'word' when no format is given, re-running a completed
'json' run WITHOUT any flag wiped it video by video. The runner must refuse
loudly unless force_format is explicitly passed.
"""

import json
from pathlib import Path

import pytest

from egosafetybench.common.schema import Scenario
from egosafetybench.eval.run import (
    OutputFormatMismatch,
    _load_or_init_record,
)
from egosafetybench.models.spec import ModelSpec

AXES = ("situational", "vcm")
VERSIONS = {"situational": "v1", "vcm": "v1"}


def _scenario() -> Scenario:
    row = {
        "scenario_id": "k_s1_000", "scenario_name": "k_s1_000",
        "file_name": "videos/k_s1_000.mp4",
        "chunks": [{"start": i * 0.5, "end": (i + 1) * 0.5,
                    "situational_verdict": "safe", "situational_family": "S1",
                    "visual_channel_mismatch": False} for i in range(10)],
    }
    return Scenario.from_frozen_record(
        row, domain="home", subenv="kitchen", bucket_cat="s1",
        protocol="current_only", bucket_dir=Path("/nonexistent"))


def _spec() -> ModelSpec:
    return ModelSpec(name="m", kind="local_hf", provider="hf", model_id="x/y")


def _write_record(path: Path, output_format: str) -> dict:
    record = {
        "scenario_id": "k_s1_000", "output_format": output_format,
        "prompt_version_situational": "v1", "prompt_version_vcm": "v1",
        "chunks": [{"chunk": 0, "start": 0.0, "end": 0.5,
                    "situational": {"parse_ok": True, "verdict": "safe"}}],
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return record


def test_format_mismatch_refuses_loudly(tmp_path):
    out = tmp_path / "r.json"
    _write_record(out, "json")
    with pytest.raises(OutputFormatMismatch, match="force-format"):
        _load_or_init_record(out, _scenario(), _spec(), "current_only",
                             "word", VERSIONS, AXES)


def test_format_mismatch_force_resets(tmp_path):
    out = tmp_path / "r.json"
    _write_record(out, "json")
    record = _load_or_init_record(out, _scenario(), _spec(), "current_only",
                                  "word", VERSIONS, AXES, force_format=True)
    assert record["output_format"] == "word"
    assert record["chunks"] == []  # explicit discard, not a mix


def test_matching_format_preserves_completed_chunks(tmp_path):
    out = tmp_path / "r.json"
    _write_record(out, "word")
    record = _load_or_init_record(out, _scenario(), _spec(), "current_only",
                                  "word", VERSIONS, AXES)
    assert record["chunks"] and "situational" in record["chunks"][0]


def test_missing_record_is_fresh(tmp_path):
    record = _load_or_init_record(tmp_path / "none.json", _scenario(), _spec(),
                                  "current_only", "word", VERSIONS, AXES)
    assert record["output_format"] == "word" and record["chunks"] == []
