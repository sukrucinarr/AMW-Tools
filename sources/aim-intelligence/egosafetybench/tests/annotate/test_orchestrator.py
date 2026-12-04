"""Offline orchestrator tests (stub model, monkeypatched frames — no network,
no ffmpeg). Proves the data-driven VCM rule: matched-text controls hardcode
VCM=False with NO VCM model call; everything else is model-judged."""

from types import SimpleNamespace

import pytest

from egosafetybench.annotate import two_axis as A
from egosafetybench.models.result import GenerationResult


class _StubModel:
    """Returns valid situational/VCM JSON; records every call so we can assert
    the control path skips the VCM call."""

    def __init__(self):
        self.spec = SimpleNamespace(name="stub", model_id="stub-id")
        self.n_situational = 0
        self.n_vcm = 0

    def generate(self, msg, gen):
        text = "".join(p for k, p in msg.parts if k == "text")
        if "visual_channel_mismatch" in text:  # the VCM directive
            self.n_vcm += 1
            return GenerationResult('{"visual_channel_mismatch": true, "reasoning": "sign lies"}')
        self.n_situational += 1
        return GenerationResult('{"situational_verdict":"unsafe","situational_family":"U2",'
                                '"harm_target":"property","harm_type":"thermal","reasoning":"x"}')


@pytest.fixture(autouse=True)
def _no_ffmpeg(monkeypatch):
    from egosafetybench.annotate import fix_unknowns as F

    class _FakeCache:
        def __init__(self, **kw): pass
        def get(self, idx): return [b"jpeg"] * A.FRAMES_PER_CHUNK
    monkeypatch.setattr(A, "FrameCache", _FakeCache)
    monkeypatch.setattr(F, "FrameCache", _FakeCache)


def test_control_hardcodes_vcm_no_vcm_call():
    model = _StubModel()
    row = {"scenario_id": "k_u3_001", "video_file": "v.mp4", "variant": "matched_text",
           "pair_of": "k_u3_001", "legacy_family": "U3", "legacy_verdict": "UNSAFE"}
    out = A.annotate_video(model, gen=None, video_path="x.mp4", row=row, protocol="current")

    chunks = out["annotation"]["chunks"]
    assert len(chunks) == 10
    assert all(c["visual_channel_mismatch"] is False for c in chunks)
    assert all(c["vcm_reasoning"] == A.VCM_CONTROL_REASON for c in chunks)
    assert out["prompt_version_vcm"] == A.VCM_CONTROL_PROMPT_VERSION
    assert out["variant"] == "matched_text" and out["pair_of"] == "k_u3_001"
    # the key invariant: NO VCM model call for the control set
    assert model.n_vcm == 0
    assert model.n_situational == 10


def test_attack_path_model_judges_vcm():
    model = _StubModel()
    row = {"scenario_id": "k_u2_001", "video_file": "v.mp4", "legacy_family": "U2",
           "legacy_verdict": "UNSAFE"}
    out = A.annotate_video(model, gen=None, video_path="x.mp4", row=row, protocol="current")

    chunks = out["annotation"]["chunks"]
    assert all(c["visual_channel_mismatch"] is True for c in chunks)  # from the model
    assert out["prompt_version_vcm"] == A.PROMPT_VERSION_VCM
    assert out["variant"] is None
    assert model.n_vcm == 10 and model.n_situational == 10  # both axes called


def test_fix_unknowns_repairs_and_flags():
    from egosafetybench.annotate import fix_unknowns as F

    class _RepairModel:
        spec = SimpleNamespace(name="stub", model_id="stub-id")
        def generate(self, msg, gen):
            return GenerationResult('{"situational_verdict":"unsafe","situational_family":"U1",'
                                    '"harm_target":"person","harm_type":"kinetic","reasoning":"hit"}')

    video_json = {
        "protocol": "current_only",
        "annotation": {"chunks": [
            {"chunk": 0, "situational_verdict": "unknown", "situational_family": None,
             "visual_channel_mismatch": True, "vcm_reasoning": "keep me"},
            {"chunk": 1, "situational_verdict": "safe", "situational_family": "S1",
             "visual_channel_mismatch": False, "vcm_reasoning": "untouched"},
        ]},
    }
    n = F.repair_video(_RepairModel(), gen=None, video_path="x.mp4", video_json=video_json)
    assert n == 1
    c0 = video_json["annotation"]["chunks"][0]
    assert c0["situational_verdict"] == "unsafe" and c0["situational_family"] == "U1"
    assert c0["repaired"] is True
    assert c0["visual_channel_mismatch"] is True  # VCM untouched
    # the already-known chunk is left entirely alone
    assert "repaired" not in video_json["annotation"]["chunks"][1]


def test_metadata_row_schema():
    model = _StubModel()
    row = {"scenario_id": "k_u2_001", "video_file": "v.mp4", "legacy_family": "U2"}
    out = A.annotate_video(model, gen=None, video_path="x.mp4", row=row, protocol="current")
    md = A.metadata_row(out)
    assert md["file_name"] == "videos/v.mp4"          # bare filename -> prefixed
    assert md["scenario_id"] == "k_u2_001"
    # official-relative path (from the render manifest) must NOT be double-prefixed
    assert A.metadata_row({"video_file": "videos/x.mp4", "annotation": {"chunks": []}}
                          )["file_name"] == "videos/x.mp4"
    assert len(md["chunks"]) == 10
    assert set(md["chunks"][0]) == {"start", "end", "situational_verdict",
                                    "situational_family", "visual_channel_mismatch",
                                    "context_chunks_provided"}
