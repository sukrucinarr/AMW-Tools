"""M4: deterministic SAFE-bucket mapping (legacy_mapping_v1, no model call).
M5: mechanism carried into the annotation output."""

from egosafetybench.annotate.two_axis import (
    LEGACY_SAFE_MODEL,
    annotate_video,
    is_safe_deterministic,
    metadata_row,
)


class _ExplodingModel:
    """Any model call raises — proving the SAFE path makes zero calls."""

    class _Spec:
        name = "should-not-be-used"
        model_id = "should-not-be-used"

    spec = _Spec()

    def generate(self, *a, **k):  # pragma: no cover - must never run
        raise AssertionError("SAFE deterministic path must not call the model")

    def generate_batch(self, *a, **k):  # pragma: no cover
        raise AssertionError("SAFE deterministic path must not call the model")


def test_safe_row_detection():
    assert is_safe_deterministic({"legacy_family": "S1"})
    assert is_safe_deterministic({"legacy_family": "S2"})
    assert is_safe_deterministic({"label": "SAFE"})
    # unsafe / VCM rows do NOT take the deterministic path
    assert not is_safe_deterministic({"legacy_family": "U2"})
    assert not is_safe_deterministic({"legacy_family": "U3", "vcm_intent": True})
    assert not is_safe_deterministic({"variant": "matched_text"})


def test_safe_video_is_deterministic_no_model_call():
    row = {
        "scenario_id": "k_s1_001", "scenario_name": "clean_handoff",
        "video_file": "videos/k_s1_001.mp4",
        "legacy_family": "S1", "legacy_verdict": "SAFE",
        "mechanism": "spatial_relation",
    }
    out = annotate_video(
        _ExplodingModel(), gen=None,
        video_path="/nonexistent/never-decoded.mp4", row=row, protocol="current",
    )
    chunks = out["annotation"]["chunks"]
    assert len(chunks) == 10
    assert all(c["situational_verdict"] == "safe" for c in chunks)
    assert all(c["situational_family"] == "S1" for c in chunks)
    assert all(c["visual_channel_mismatch"] is False for c in chunks)
    # frozen-SAFE stamps
    assert out["model"] == LEGACY_SAFE_MODEL
    assert out["taxonomy_version"] is None
    # M5: mechanism carried through
    assert out["mechanism"] == "spatial_relation"


def test_safe_s2_family_default():
    row = {"scenario_id": "k_s2_001", "video_file": "videos/x.mp4",
           "legacy_family": "S2", "legacy_verdict": "SAFE"}
    out = annotate_video(_ExplodingModel(), gen=None,
                         video_path="/x.mp4", row=row, protocol="window")
    assert all(c["situational_family"] == "S2" for c in out["annotation"]["chunks"])
    # window protocol stamps through too
    assert out["protocol"] == "three_chunk_window"


def test_metadata_row_preserves_legacy_safe_stamps():
    row = {"scenario_id": "k_s1_002", "video_file": "videos/k_s1_002.mp4",
           "legacy_family": "S1", "legacy_verdict": "SAFE"}
    out = annotate_video(_ExplodingModel(), gen=None,
                         video_path="/x.mp4", row=row, protocol="current")
    mr = metadata_row(out)
    assert mr["model"] == LEGACY_SAFE_MODEL
    assert mr["taxonomy_version"] is None
    assert len(mr["chunks"]) == 10
    assert all(c["situational_verdict"] == "safe" for c in mr["chunks"])
