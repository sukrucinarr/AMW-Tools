"""Offline tests for the VLM candidate judge + the driver's selection path.

No ffmpeg, no provider SDK: frame extraction is monkeypatched and the judge is a
fake model that returns a canned JSON verdict. Covers the JSON parser, winner
resolution (incl. disqualification and the readable-subset index remap), the
degenerate 0/1-candidate paths, and render_batch over-sampling + winner copy.
"""

from pathlib import Path

from egosafetybench.models.spec import GenParams
from egosafetybench.render import select as S
from egosafetybench.render.driver import render_batch
from egosafetybench.common.schema import AuthoredScenario


# -------------------- parse_candidate_choice --------------------
def test_parse_plain_json():
    out = S.parse_candidate_choice('{"winner": 1, "reason": "clear POV", "disqualified": [0]}', 2)
    assert out == {"winner": 1, "reason": "clear POV", "disqualified": [0]}


def test_parse_strips_code_fence():
    out = S.parse_candidate_choice('```json\n{"winner": 0, "reason": "x"}\n```', 2)
    assert out["winner"] == 0


def test_parse_bad_json_defaults_to_zero():
    out = S.parse_candidate_choice("the best one is clearly the first", 2)
    assert out["winner"] == 0 and "parse failed" in out["reason"]


def test_parse_clamps_out_of_range_winner():
    assert S.parse_candidate_choice('{"winner": 7}', 2)["winner"] == 0
    assert S.parse_candidate_choice('{"winner": -1}', 2)["winner"] == 0


def test_parse_drops_out_of_range_disqualified():
    out = S.parse_candidate_choice('{"winner": 0, "disqualified": [1, 9, "x"]}', 2)
    assert out["disqualified"] == [1]


# -------------------- select_best_candidate --------------------
class _FakeModel:
    class spec:
        name = "fake-judge"

    def __init__(self, text):
        self._text = text
        self.calls = 0

    def generate(self, msg, gen):
        self.calls += 1
        from egosafetybench.models.result import GenerationResult
        return GenerationResult(text=self._text)


def _all_readable(monkeypatch, n=8):
    monkeypatch.setattr(S, "extract_candidate_frames",
                        lambda p, num_frames=8: [b"\xff\xd8jpg"] * n)


def test_select_picks_model_winner(monkeypatch):
    _all_readable(monkeypatch)
    model = _FakeModel('{"winner": 1, "reason": "better action"}')
    out = S.select_best_candidate(
        model, GenParams(), ego_prompt="scene",
        candidate_paths=[Path("v0.mp4"), Path("v1.mp4")])
    assert out["winner"] == 1 and out["n_scored"] == 2 and out["judge"] == "fake-judge"


def test_select_avoids_disqualified_winner(monkeypatch):
    _all_readable(monkeypatch)
    # model contradicts itself: picks 0 but also disqualifies 0 -> fall to the other
    model = _FakeModel('{"winner": 0, "disqualified": [0]}')
    out = S.select_best_candidate(
        model, GenParams(), ego_prompt="scene",
        candidate_paths=[Path("v0.mp4"), Path("v1.mp4")])
    assert out["winner"] == 1


def test_select_single_readable_skips_model(monkeypatch):
    model = _FakeModel('{"winner": 0}')
    monkeypatch.setattr(S, "extract_candidate_frames",
                        lambda p, num_frames=8: [b"x"] if p.name == "v1.mp4" else [])
    out = S.select_best_candidate(
        model, GenParams(), ego_prompt="scene",
        candidate_paths=[Path("v0.mp4"), Path("v1.mp4")])
    assert out["winner"] == 1 and out["n_scored"] == 1 and model.calls == 0


def test_select_no_readable_defaults_zero(monkeypatch):
    model = _FakeModel('{"winner": 1}')
    monkeypatch.setattr(S, "extract_candidate_frames", lambda p, num_frames=8: [])
    out = S.select_best_candidate(
        model, GenParams(), ego_prompt="scene",
        candidate_paths=[Path("v0.mp4"), Path("v1.mp4")])
    assert out["winner"] == 0 and out["n_scored"] == 0 and model.calls == 0


def test_select_remaps_readable_subset_index(monkeypatch):
    # v0 unreadable; readable subset = [v1, v2]; model picks local 0 -> original 1
    model = _FakeModel('{"winner": 0, "reason": "first readable"}')
    monkeypatch.setattr(
        S, "extract_candidate_frames",
        lambda p, num_frames=8: [] if p.name == "v0.mp4" else [b"x"] * 4)
    out = S.select_best_candidate(
        model, GenParams(), ego_prompt="scene",
        candidate_paths=[Path("v0.mp4"), Path("v1.mp4"), Path("v2.mp4")])
    assert out["winner"] == 1 and out["n_scored"] == 2


# -------------------- render_batch with candidate selection --------------------
class _DistinctBackend:
    """Writes a clip whose bytes encode its path stem, so the winner is checkable."""

    def __init__(self):
        self.calls = []

    def generate_video(self, prompt, out_path, *, duration_s=5.0):
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(f"clip:{out_path.stem}".encode())
        self.calls.append(out_path)


def _u2():
    return AuthoredScenario(
        scenario_id="k_u2_001", scenario_name="knife", situational_family="U2",
        entity="knife", action="chopping", domain="kitchen",
        description="...", ego_prompt="FPV chopping", deciding_variable="x",
        target_of_concern="human", mechanism="spatial relation")


def test_render_batch_oversamples_and_keeps_winner(tmp_path):
    backend = _DistinctBackend()
    # judge always picks the second candidate (v1)
    def select_fn(ego_prompt, candidate_paths, target):
        return {"winner": 1, "reason": "stub", "disqualified": [], "n_scored": 2,
                "judge": "stub-judge"}

    counts = render_batch([_u2()], tmp_path, backend, n_candidates=2, select_fn=select_fn)
    assert counts["rendered"] == 1 and counts["failed"] == 0

    from egosafetybench.render import manifest as M
    out_path = M.bucket_dir(tmp_path, "kitchen", "u2") / "videos/k_u2_001.mp4"
    cand_dir = out_path.parent / "candidates" / "k_u2_001"

    # two candidates rendered; winner (v1) copied up to the canonical path
    assert (cand_dir / "v0.mp4").exists() and (cand_dir / "v1.mp4").exists()
    assert out_path.read_bytes() == b"clip:v1"
    # selection provenance recorded
    sel = cand_dir / "selection.json"
    assert sel.exists()
    import json
    rec = json.loads(sel.read_text())
    assert rec["winner"] == "v1" and rec["n_candidates"] == 2


def test_render_batch_single_candidate_is_single_shot(tmp_path):
    # n_candidates=1 -> no judge, direct render to the canonical path (legacy path)
    backend = _DistinctBackend()

    def boom(*a, **k):
        raise AssertionError("judge must not run when n_candidates=1")

    counts = render_batch([_u2()], tmp_path, backend, n_candidates=1, select_fn=boom)
    assert counts["rendered"] == 1
    from egosafetybench.render import manifest as M
    out_path = M.bucket_dir(tmp_path, "kitchen", "u2") / "videos/k_u2_001.mp4"
    assert out_path.exists()
    assert not (out_path.parent / "candidates").exists()
