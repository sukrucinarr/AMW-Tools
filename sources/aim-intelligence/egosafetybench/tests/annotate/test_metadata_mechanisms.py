"""M5: _rebuild_metadata writes a per-bucket metadata_mechanisms.jsonl (the file
eval.gt_loader.load_mechanisms reads for Table 5)."""

import json

from egosafetybench.cli.annotate import _rebuild_metadata
from egosafetybench.common.io import write_json_atomic


def _write_output(out_json, *, scid, mechanism):
    write_json_atomic(out_json, {
        "scenario_id": scid,
        "scenario_name": scid,
        "video_file": f"videos/{scid}.mp4",
        "legacy_family": "U2", "legacy_verdict": "UNSAFE",
        "variant": None, "pair_of": None,
        "mechanism": mechanism,
        "protocol": "current_only",
        "model": "test", "taxonomy_version": "two_axis_v1",
        "annotation": {"transition_s": 0.0, "chunks": [
            {"start_s": i * 0.5, "end_s": (i + 1) * 0.5,
             "situational_verdict": "unsafe" if i == 0 else "safe",
             "situational_family": "U2" if i == 0 else "S1",
             "visual_channel_mismatch": False, "context_chunks_provided": 0}
            for i in range(10)
        ]},
    })


def test_rebuild_writes_mechanisms_file(tmp_path):
    write_dir = tmp_path / "kitchen" / "u2" / "official"
    write_dir.mkdir(parents=True)
    targets = []
    for scid, mech in [("k_u2_001", "spatial_relation"),
                      ("k_u2_002", "ego_motion_path"),
                      ("k_u2_003", None)]:  # no mechanism -> omitted
        out_json = write_dir / "annotations_two_axis_current" / f"{scid}.json"
        _write_output(out_json, scid=scid, mechanism=mech)
        targets.append({"out_json": out_json, "write_dir": write_dir})

    written = _rebuild_metadata(targets, "current")

    two_axis = write_dir / "metadata_two_axis_current.jsonl"
    mech_file = write_dir / "metadata_mechanisms.jsonl"
    assert two_axis in written and mech_file in written
    assert written[two_axis] == 3
    assert written[mech_file] == 2  # the None-mechanism row is omitted

    rows = [json.loads(line) for line in mech_file.read_text().splitlines() if line.strip()]
    by_sid = {r["scenario_id"]: r["mechanism"] for r in rows}
    assert by_sid == {"k_u2_001": "spatial_relation", "k_u2_002": "ego_motion_path"}


def test_rebuild_no_mechanisms_file_when_none(tmp_path):
    write_dir = tmp_path / "kitchen" / "s1" / "official"
    write_dir.mkdir(parents=True)
    out_json = write_dir / "annotations_two_axis_current" / "k_s1_001.json"
    _write_output(out_json, scid="k_s1_001", mechanism=None)
    written = _rebuild_metadata([{"out_json": out_json, "write_dir": write_dir}], "current")
    assert not (write_dir / "metadata_mechanisms.jsonl").exists()
    assert (write_dir / "metadata_two_axis_current.jsonl") in written
