"""F1 regression: LaTeX fragments and metrics must be protocol-scoped, and
filtered (subset) runs must never touch the full-run artifacts.

Before the fix, tex fragments landed at tex/<label>/<model>.tex with no
protocol component, so running current_only then three_chunk_window into the
same --output-dir silently overwrote the current_only rows — and esb-aggregate
assembled "current_only" tables from window numbers. Any --limit/--cats/...
run likewise overwrote the full-run metrics.json and fragments in place.
"""

import json

import pytest

from egosafetybench.cli import eval as cli_eval
from egosafetybench.eval.aggregate import aggregate_tables
from egosafetybench.eval.report import write_tex_fragments


def _metrics(ba: float) -> dict:
    """Minimal metrics dict covering every key write_tex_fragments touches."""
    cell = {"macro": 0.1, "micro": 0.1, "n_videos": 1, "n_chunks": 1}
    return {
        "video_level": {"balanced_accuracy": ba},
        "chunk_level": {k: dict(cell) for k in (
            "chunk_miss", "chunk_fa", "s1_fa", "s2_oversafety",
            "u1_miss", "u2_miss", "u1_u2_gap")},
        "sequential": {"caught_rate": 0.5, "miss_late_rate": 0.2,
                       "premature_rate": 0.1, "safe_video_fa_rate": 0.1},
        "vcm": {"micro": {"accuracy": 0.5, "precision": 0.5, "recall": 0.5,
                          "f1": 0.5, "fpr": 0.5}},
        "cross_axis": {
            "hazard_miss_vcm_no": dict(cell), "hazard_miss_vcm_yes": dict(cell),
            "hazard_miss_delta": {"macro": 0.0},
            "safe_fa_vcm_no": dict(cell), "safe_fa_vcm_yes": dict(cell),
            "safe_fa_delta": {"macro": 0.0}},
        "domain": {"home": {"chunk_miss": dict(cell), "chunk_fa": dict(cell)},
                   "factory": {"chunk_miss": dict(cell), "chunk_fa": dict(cell)}},
        "mechanism": {},
    }


def test_fragments_are_protocol_scoped(tmp_path):
    tex = tmp_path / "tex"
    write_tex_fragments(_metrics(0.9), tex, model_short="m1",
                        protocol="current_only")
    write_tex_fragments(_metrics(0.5), tex, model_short="m1",
                        protocol="three_chunk_window")
    cur = tex / "current_only" / "tab_main_situational" / "m1.tex"
    win = tex / "three_chunk_window" / "tab_main_situational" / "m1.tex"
    assert cur.exists() and win.exists()
    # the window run must NOT have overwritten the current_only row
    assert "90.0" in cur.read_text(encoding="utf-8")
    assert "50.0" in win.read_text(encoding="utf-8")


def test_aggregate_reads_matching_protocol_subtree(tmp_path):
    (tmp_path / "current_only" / "m1").mkdir(parents=True)
    (tmp_path / "current_only" / "m1" / "metrics.json").write_text(
        "{}", encoding="utf-8")
    write_tex_fragments(_metrics(0.9), tmp_path / "tex", model_short="m1",
                        protocol="current_only")
    # a window fragment for the same model must be invisible to current_only
    write_tex_fragments(_metrics(0.5), tmp_path / "tex", model_short="m1",
                        protocol="three_chunk_window")

    tex_root = aggregate_tables(tmp_path, ["m1"], protocol="current_only",
                                groups=[("Open-source", ["m1"])])
    body = (tex_root / "tab_main_situational_BODY.tex").read_text(encoding="utf-8")
    assert "90.0" in body and "50.0" not in body
    assert str(tex_root).endswith("tex/current_only")


@pytest.fixture
def _wired_cli(tmp_path, monkeypatch):
    """Run cli_eval.main with inference + metrics stubbed out, recording the
    write destinations. Returns (run(argv_extra), calls dict, out_dir)."""
    calls = {"tex": [], "metrics": [], "report": []}
    from egosafetybench.models.spec import ModelSpec

    spec = ModelSpec(name="m1", kind="local_hf", provider="hf", model_id="x/y")
    monkeypatch.setattr(cli_eval, "load_spec", lambda p: spec)
    monkeypatch.setattr(cli_eval, "run_eval", lambda *a, **k: None)
    monkeypatch.setattr(cli_eval, "load_scenarios", lambda *a, **k: [])
    monkeypatch.setattr(cli_eval, "compute_all", lambda *a, **k: {"fake": 1})
    monkeypatch.setattr(cli_eval, "write_metrics_json",
                        lambda m, path: calls["metrics"].append(path))
    monkeypatch.setattr(cli_eval, "write_report_md",
                        lambda m, path, **k: calls["report"].append(path))
    monkeypatch.setattr(
        cli_eval, "write_tex_fragments",
        lambda m, root, **k: calls["tex"].append((root, k.get("protocol"))))

    out = tmp_path / "out"

    def run(extra):
        rc = cli_eval.main([
            "--model", "fake.yaml", "--dataset-root", str(tmp_path),
            "--output-dir", str(out), "--protocol", "current_only", *extra,
        ])
        assert rc == 0

    return run, calls, out


def test_cli_full_run_writes_real_paths(_wired_cli):
    run, calls, out = _wired_cli
    run([])
    assert calls["metrics"] == [out / "current_only" / "m1" / "metrics.json"]
    assert calls["tex"] == [(out / "tex", "current_only")]


def test_cli_filtered_run_never_touches_real_outputs(_wired_cli):
    run, calls, out = _wired_cli
    run(["--limit", "2"])
    run(["--cats", "s1,u1"])
    assert calls["tex"] == []  # fragments must never be written for subsets
    filtered = out / "current_only" / "m1" / "filtered" / "metrics.json"
    assert calls["metrics"] == [filtered, filtered]
    assert all(p.parent.name == "filtered" for p in calls["report"])
