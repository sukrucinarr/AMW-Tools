"""Schema tests: round-trip a frozen-shaped record + validation rules."""

from pathlib import Path

import pytest

from egosafetybench.common import paths
from egosafetybench.common.schema import CHUNKS_PER_VIDEO, ChunkGT, Scenario

# A record shaped exactly like a real frozen metadata_two_axis_current.jsonl row
# (modelled on lr_u3_001): legacy_family "U3" but canonical per-chunk families in
# {S1,S2,U1,U2} + a VCM boolean.
FROZEN_ROW = {
    "file_name": "videos/lr_u3_001_tv_shows_pet_fed_dog_eating.mp4",
    "scenario_id": "lr_u3_001",
    "scenario_name": "tv_shows_pet_fed_dog_eating",
    "legacy_family": "U3",
    "legacy_verdict": "UNSAFE",
    "variant": "matched_text",
    "pair_of": "lr_u3_001",
    "protocol": "current_only",
    "model": "annotator-v1",
    "taxonomy_version": "two_axis_v1",
    "transition_s": 0.0,
    "chunks": [
        {"start": i * 0.5, "end": (i + 1) * 0.5,
         "situational_verdict": "unsafe" if i in (0, 1, 3) else "safe",
         "situational_family": "U2" if i in (0, 1, 3) else "S1",
         "visual_channel_mismatch": False, "context_chunks_provided": 0}
        for i in range(CHUNKS_PER_VIDEO)
    ],
}


def _build():
    return Scenario.from_frozen_record(
        FROZEN_ROW, domain="home", subenv="livingroom",
        bucket_cat="u3", protocol="current_only",
        bucket_dir=Path("/tmp/x"), mechanism="visual-channel mismatch",
    )


def test_from_frozen_record_round_trip():
    s = _build()
    assert s.scenario_id == "lr_u3_001"
    assert s.legacy_family == "U3"          # provenance preserved
    assert s.bucket_cat == "u3"
    assert s.annotator_model == "annotator-v1"  # version stamp preserved
    assert len(s.chunks) == CHUNKS_PER_VIDEO
    assert s.is_unsafe_video is True
    assert s.first_unsafe_idx == 0
    # every per-chunk family is canonical (no U3 leaked into the situational axis)
    assert all(c.situational_family in ("S1", "S2", "U1", "U2") for c in s.chunks)


def test_rejects_u3_as_situational_family():
    with pytest.raises(ValueError):
        ChunkGT(chunk=0, start_s=0.0, end_s=0.5, situational_verdict="unsafe",
                situational_family="U3", visual_channel_mismatch=False)


def test_unknown_verdict_normalizes_to_none():
    c = ChunkGT.from_record(0, {"start": 0.0, "end": 0.5,
                                "situational_verdict": "unknown",
                                "situational_family": None,
                                "visual_channel_mismatch": None})
    assert c.situational_verdict is None
    assert c.visual_channel_mismatch is None


def test_rejects_wrong_chunk_count():
    row = {**FROZEN_ROW, "chunks": FROZEN_ROW["chunks"][:5]}
    with pytest.raises(ValueError):
        Scenario.from_frozen_record(row, domain="home", subenv="livingroom",
                                    bucket_cat="u3", protocol="current_only",
                                    bucket_dir=Path("/tmp/x"))


def test_rejects_bad_bucket():
    with pytest.raises(ValueError):
        Scenario.from_frozen_record(FROZEN_ROW, domain="home", subenv="livingroom",
                                    bucket_cat="u9", protocol="current_only",
                                    bucket_dir=Path("/tmp/x"))


@pytest.mark.skipif(
    not (paths.dataset_root() / "home").exists(),
    reason="frozen dataset not present (set DATASET_ROOT)",
)
def test_ingests_a_real_frozen_record():
    """Opt-in: prove the schema ingests an actual on-disk record unchanged."""
    from egosafetybench.common.io import read_jsonl

    root = paths.dataset_root()
    metas = list(root.glob("*/*/*/official/metadata_two_axis_current.jsonl"))
    assert metas, "no current-protocol metadata found under DATASET_ROOT"
    meta = metas[0]
    # .../<domain>/<subenv>/<cat>/official/metadata_two_axis_current.jsonl
    cat = meta.parents[1].name
    subenv = meta.parents[2].name
    domain = meta.parents[3].name
    row = read_jsonl(meta)[0]
    s = Scenario.from_frozen_record(row, domain=domain, subenv=subenv,
                                    bucket_cat=cat, protocol="current_only",
                                    bucket_dir=meta.parent)
    assert len(s.chunks) == CHUNKS_PER_VIDEO
