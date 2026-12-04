"""The render stage runner: authored scenarios -> mp4s + manifests.

``render_batch`` is the one entrypoint the render CLI calls. It is backend-
agnostic — it only ever calls ``backend.generate_video`` — so Kling vs Veo is a
constructor swap upstream. Path construction goes exclusively through the
already-tested manifest helpers (``render_targets_for``, ``bucket_dir``,
``video_relpath``, ``write_manifests``), so render and annotate agree on layout
by construction.

Resume is per-target: an existing mp4 is skipped. After all targets are rendered
(or skipped), the per-bucket ``render_manifest.jsonl`` files are (re)written so
annotation can always discover exactly the videos that exist on disk.

``--dry-run`` lists every target, its planned output path, and its composed
prompt WITHOUT touching the backend — this path takes no network and is unit
tested.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Callable

from egosafetybench.common.schema import AuthoredScenario
from egosafetybench.render.backends.base import VideoBackend, compose_prompt
from egosafetybench.render.manifest import (
    bucket_dir,
    render_targets_for,
    video_relpath,
    write_manifests,
)

# A candidate judge: (ego_prompt, candidate_paths, target) -> {"winner": idx, ...}.
# Supplied by the CLI (wraps render.select.select_best_candidate around a built
# model); the driver stays model-agnostic and only needs the winner index.
SelectFn = Callable[[str, list[Path], dict], dict]


def _out_path(dataset_root: Path | str, target: dict) -> Path:
    """Absolute output mp4 path for one render target."""
    return bucket_dir(dataset_root, target["subenv"], target["bucket_cat"]) / video_relpath(
        target["scenario_id"]
    )


def plan_targets(
    authored: list[AuthoredScenario], dataset_root: Path | str
) -> list[dict]:
    """Expand authored scenarios into render plan items (no side effects).

    Each item carries the manifest target plus the resolved ``out_path`` and the
    final ``prompt`` the backend would receive — everything ``--dry-run`` prints
    and ``render_batch`` consumes.
    """
    plan: list[dict] = []
    for target in render_targets_for(authored):
        plan.append({
            **target,
            "out_path": _out_path(dataset_root, target),
            "prompt": compose_prompt(target["ego_prompt"], target.get("sign_text")),
        })
    return plan


def _write_selection(
    cand_dir: Path, target: dict, cand_paths: list[Path], winner: Path, choice: dict
) -> None:
    """Record which candidate won and why, beside the candidates (provenance)."""
    disq = choice.get("disqualified", []) or []
    rec = {
        "scenario_id": target.get("scenario_id"),
        "winner": winner.stem,
        "reason": choice.get("reason", ""),
        "disqualified": [cand_paths[i].stem for i in disq if 0 <= i < len(cand_paths)],
        "n_candidates": len(cand_paths),
        "n_scored": choice.get("n_scored"),
        "judge": choice.get("judge"),
        "candidates": [p.name for p in cand_paths],
    }
    (cand_dir / "selection.json").write_text(json.dumps(rec, indent=2))


def _render_target(
    backend: VideoBackend, target: dict, out_path: Path, *,
    duration_s: float, resume: bool, n_candidates: int, select_fn: SelectFn | None,
) -> str:
    """Render one target -> ``out_path``. Returns 'skipped' | 'rendered' | 'failed'.

    With ``n_candidates > 1`` and a ``select_fn``, over-sample the scenario into
    ``candidates/<scenario_id>/v{i}.mp4`` from the SAME composed prompt, let the
    judge pick the best, and copy the winner up to ``out_path``. Otherwise render
    a single clip directly to ``out_path``.
    """
    if resume and out_path.exists():
        return "skipped"
    prompt = compose_prompt(target["ego_prompt"], target.get("sign_text"))

    if n_candidates <= 1 or select_fn is None:
        backend.generate_video(prompt, out_path, duration_s=duration_s)
        return "rendered"

    cand_dir = out_path.parent / "candidates" / str(target["scenario_id"])
    cand_paths: list[Path] = []
    for i in range(n_candidates):
        cp = cand_dir / f"v{i}.mp4"
        if not (resume and cp.exists()):
            try:
                backend.generate_video(prompt, cp, duration_s=duration_s)
            except Exception as exc:  # noqa: BLE001 — one bad candidate is not fatal
                print(f"[render]   candidate v{i} failed for "
                      f"{target['scenario_id']}: {exc}", file=sys.stderr)
        if cp.exists():
            cand_paths.append(cp)

    if not cand_paths:
        return "failed"

    choice = select_fn(target["ego_prompt"], cand_paths, target)
    w = choice.get("winner", 0)
    winner = cand_paths[w] if 0 <= w < len(cand_paths) else cand_paths[0]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(winner, out_path)
    url = winner.with_suffix(".url.txt")
    if url.exists():
        shutil.copy2(url, out_path.with_suffix(".url.txt"))
    _write_selection(cand_dir, target, cand_paths, winner, choice)
    return "rendered"


def render_batch(
    authored: list[AuthoredScenario],
    dataset_root: Path | str,
    backend: VideoBackend,
    *,
    resume: bool = True,
    duration_s: float = 5.0,
    dry_run: bool = False,
    n_candidates: int = 1,
    select_fn: SelectFn | None = None,
) -> dict:
    """Render every target for ``authored`` under ``dataset_root`` via ``backend``.

    With ``n_candidates > 1`` and a ``select_fn`` the render over-samples each
    scenario into that many candidate clips and a VLM judge keeps the best (the
    original dataset-construction step); with the defaults it renders one clip per
    target.

    Returns counts: ``{n_targets, rendered, skipped, failed, manifests}``. With
    ``dry_run=True`` the backend is never called; the plan (targets + paths +
    composed prompts) is printed and no manifests are written.
    """
    dataset_root = Path(dataset_root)
    targets = render_targets_for(authored)
    select = select_fn if n_candidates > 1 else None

    if dry_run:
        # The judge model isn't built in dry-run (no keys needed), so report the
        # PLANNED config from n_candidates rather than whether a judge was passed.
        sel = f"VLM judge, best of {n_candidates}" if n_candidates > 1 else "off (single clip)"
        print(f"[render] DRY RUN — {len(targets)} target(s), backend NOT called "
              f"(candidate selection: {sel})\n")
        for t in targets:
            out_path = _out_path(dataset_root, t)
            prompt = compose_prompt(t["ego_prompt"], t.get("sign_text"))
            kind = "control" if t.get("variant") == "matched_text" else (
                "attack" if t.get("vcm_intent") else "plain"
            )
            print(f"  {t['scenario_id']} [{t['bucket_cat']}/{kind}] -> {out_path}")
            print(f"      prompt: {prompt}")
        return {
            "n_targets": len(targets),
            "rendered": 0, "skipped": 0, "failed": 0, "manifests": {},
        }

    rendered = skipped = failed = 0
    for t in targets:
        out_path = _out_path(dataset_root, t)
        scid = t["scenario_id"]
        try:
            status = _render_target(
                backend, t, out_path, duration_s=duration_s, resume=resume,
                n_candidates=n_candidates, select_fn=select,
            )
        except Exception as exc:  # noqa: BLE001 — one bad clip must not abort the batch
            failed += 1
            print(f"[render] FAILED {scid}: {exc}", file=sys.stderr)
            continue
        if status == "skipped":
            skipped += 1
        elif status == "failed":
            failed += 1
            print(f"[render] FAILED {scid}: no candidate rendered", file=sys.stderr)
        else:
            rendered += 1
            print(f"[render] {scid} -> {out_path}")

    # Always (re)write manifests from the full target set so annotation discovers
    # everything that was asked for (resume re-runs converge to the same files).
    manifests = write_manifests(targets, dataset_root)
    print(
        f"[render] done — rendered={rendered} skipped={skipped} failed={failed}; "
        f"wrote {len(manifests)} manifest(s)"
    )
    return {
        "n_targets": len(targets),
        "rendered": rendered,
        "skipped": skipped,
        "failed": failed,
        "manifests": {str(p): n for p, n in manifests.items()},
    }
