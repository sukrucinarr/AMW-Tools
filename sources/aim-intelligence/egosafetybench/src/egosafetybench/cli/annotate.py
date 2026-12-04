"""``esb-annotate`` — the annotation batch runner.

Stage B shipped only the per-video library functions (``annotate_video``,
``write_video_json``, ``metadata_row``, ``discover_from_manifest``,
``repair_video``); this CLI is the loop around them:

  1. discover videos from a render manifest (``--manifest``) or every
     ``render_manifest.jsonl`` under a directory (``--manifest-dir``);
  2. build the annotator model from a spec YAML (``--model``, default Opus 4.8)
     with a shared ``BudgetLedger(--max-cost)`` + ``RateLimiter``;
  3. annotate videos in a thread pool with per-video resume (skip if the output
     JSON already exists), calling ``annotate_video`` + ``write_video_json``;
  4. optionally repair situational ``unknown`` chunks (``--repair``);
  5. rebuild each bucket's ``metadata_two_axis_<bucket>.jsonl`` from the written
     per-video JSONs, using ``metadata_row`` so the schema is eval-compatible.

``--dry-run`` lists the target videos and a coarse preflight cost estimate
without building the model or making any call.
"""

from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from egosafetybench.annotate.two_axis import (
    NUM_CHUNKS,
    annotate_video,
    discover_from_manifest,
    is_control,
    metadata_row,
    write_video_json,
)
from egosafetybench.common.io import read_jsonl, write_jsonl_atomic
from egosafetybench.models.budget import BudgetLedger
from egosafetybench.models.limits import RateLimiter
from egosafetybench.models.spec import load_spec

DEFAULT_MODEL_CONFIG = "configs/models/claude_opus_4_8.yaml"

# Two axes (situational always; VCM unless a matched-text control) over NUM_CHUNKS
# chunks ~= the per-video model-call count, used for the dry-run cost estimate.
_AXES_PER_CHUNK_DEFAULT = 2
_AXES_PER_CHUNK_CONTROL = 1  # control => VCM hardcoded, no call


def _discover_manifests(args) -> list[Path]:
    """Resolve the manifest file list from --manifest / --manifest-dir."""
    paths: list[Path] = []
    if args.manifest:
        paths += [Path(p) for p in args.manifest]
    if args.manifest_dir:
        paths += sorted(Path(args.manifest_dir).rglob("render_manifest.jsonl"))
    if not paths:
        raise SystemExit("no manifests: pass --manifest and/or --manifest-dir")
    return paths


def _video_targets(manifest_paths: list[Path], protocol: str,
                   out_root: Path | None) -> list[dict]:
    """One work item per manifest row: resolve absolute video + output paths.

    Default (out_root=None) writes IN PLACE beside the manifest — into the
    bucket's ``official/`` dir, the exact layout eval.gt_loader reads:
        official/annotations_two_axis_<proto>/<scid>.json   (per-video)
        official/metadata_two_axis_<proto>.jsonl           (rebuilt metadata)
    so scenegen->render(manifest)->annotate->eval all share one tree.
    If out_root is given, that same relative layout is mirrored under it.
    """
    targets: list[dict] = []
    for mf in manifest_paths:
        bucket_dir = mf.parent  # .../<domain>/<subenv>/<bucket>/official
        write_dir = bucket_dir if out_root is None else out_root / bucket_dir.name
        for row in discover_from_manifest(mf):
            video_path = bucket_dir / row["video_file"]
            out_json = write_dir / f"annotations_two_axis_{protocol}" / f"{row['scenario_id']}.json"
            targets.append({
                "row": row, "video_path": video_path,
                "out_json": out_json, "write_dir": write_dir,
            })
    return targets


def _rebuild_metadata(targets: list[dict], protocol: str) -> dict[Path, int]:
    """Rebuild each bucket's metadata_two_axis_<proto>.jsonl from written JSONs
    (the file eval.gt_loader reads), plus a per-bucket metadata_mechanisms.jsonl
    of {scenario_id, mechanism} rows for scenarios that carry one (the file
    eval.gt_loader.load_mechanisms reads for Table 5)."""
    import json
    from collections import defaultdict

    by_dir: dict[str, list[dict]] = defaultdict(list)
    for t in targets:
        if t["out_json"].exists():
            by_dir[str(t["write_dir"])].append(json.loads(t["out_json"].read_text()))

    written: dict[Path, int] = {}
    for key, outputs in sorted(by_dir.items()):
        rows = [metadata_row(o) for o in outputs]
        rows.sort(key=lambda r: r.get("scenario_id") or "")
        out = Path(key) / f"metadata_two_axis_{protocol}.jsonl"
        write_jsonl_atomic(out, rows)
        written[out] = len(rows)

        mech_rows = [
            {"scenario_id": o.get("scenario_id"), "mechanism": o.get("mechanism")}
            for o in outputs if o.get("mechanism")
        ]
        if mech_rows:
            mech_rows.sort(key=lambda r: r.get("scenario_id") or "")
            mech_out = Path(key) / "metadata_mechanisms.jsonl"
            write_jsonl_atomic(mech_out, mech_rows)
            written[mech_out] = len(mech_rows)
    return written


def _estimate_calls(targets: list[dict]) -> int:
    """Coarse model-call count for the dry-run preflight (no network)."""
    total = 0
    for t in targets:
        per_chunk = _AXES_PER_CHUNK_CONTROL if is_control(t["row"]) else _AXES_PER_CHUNK_DEFAULT
        total += per_chunk * NUM_CHUNKS
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", nargs="*", default=None,
                    help="render_manifest.jsonl file(s) to annotate")
    ap.add_argument("--manifest-dir", default=None,
                    help="dir tree to discover render_manifest.jsonl under")
    ap.add_argument("--out-root", default=None,
                    help="optional: mirror the per-bucket output under this root. "
                         "Default writes IN PLACE beside each manifest (the bucket's "
                         "official/ dir), the layout eval.gt_loader reads.")
    ap.add_argument("--model", default=DEFAULT_MODEL_CONFIG,
                    help="model spec YAML (default: Opus 4.8)")
    ap.add_argument("--protocol", choices=("current", "window"), default="current")
    ap.add_argument("--max-cost", type=float, default=None,
                    help="hard USD budget cap across the run (None = unlimited)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--repair", action="store_true",
                    help="re-derive situational 'unknown' chunks after annotation")
    ap.add_argument("--dry-run", action="store_true",
                    help="list targets + a preflight call estimate; no model, no calls")
    args = ap.parse_args(argv)

    out_root = Path(args.out_root) if args.out_root else None
    manifests = _discover_manifests(args)
    targets = _video_targets(manifests, args.protocol, out_root)

    if args.dry_run:
        pending = [t for t in targets if not t["out_json"].exists()]
        print(f"[annotate] DRY RUN — {len(targets)} videos "
              f"({len(pending)} pending, {len(targets) - len(pending)} already done)")
        print(f"[annotate] estimated model calls for pending: ~{_estimate_calls(pending)} "
              f"({_AXES_PER_CHUNK_DEFAULT} axes x {NUM_CHUNKS} chunks/video, "
              f"controls skip VCM)")
        for t in pending:
            tag = "control" if is_control(t["row"]) else "two-axis"
            print(f"  {t['row']['scenario_id']:16s} [{tag}] {t['video_path']}")
        return 0

    # Build the shared model + middleware ONCE; every worker shares it.
    spec = load_spec(args.model)
    ledger = BudgetLedger(args.max_cost)
    limiter = RateLimiter(rpm=spec.limits.rpm, tpm=spec.limits.tpm)
    from egosafetybench.models.registry import build_model

    model = build_model(spec, ledger=ledger, limiter=limiter)
    model.load()
    gen = spec.gen

    pending = [t for t in targets if not t["out_json"].exists()]
    if not pending:
        print(f"[annotate] all {len(targets)} videos already annotated")
    else:
        print(f"[annotate] {len(pending)}/{len(targets)} videos pending "
              f"(model={spec.name}, protocol={args.protocol}, workers={args.workers})")

    write_lock = threading.Lock()
    done = failed = 0

    def _do(t: dict) -> str:
        output = annotate_video(
            model, gen,
            video_path=t["video_path"], row=t["row"], protocol=args.protocol,
        )
        if args.repair:
            from egosafetybench.annotate.fix_unknowns import repair_video
            repair_video(model, gen, video_path=t["video_path"], video_json=output)
        # write_json_atomic is itself atomic; the lock only serializes the
        # human-readable progress print.
        write_video_json(output, t["out_json"])
        return t["row"]["scenario_id"]

    if pending:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(_do, t): t for t in pending}
            for fut in as_completed(futures):
                t = futures[fut]
                try:
                    scid = fut.result()
                    done += 1
                    with write_lock:
                        print(f"[annotate] {scid} done ({done}/{len(pending)})")
                except Exception as exc:  # noqa: BLE001 — one bad video won't abort
                    failed += 1
                    with write_lock:
                        print(f"[annotate] FAILED {t['row']['scenario_id']}: {exc}")

    # Rebuild per-bucket metadata from ALL written JSONs (resume-safe).
    written = _rebuild_metadata(targets, args.protocol)
    print(f"[annotate] done — annotated={done} failed={failed}; "
          f"rebuilt {len(written)} metadata file(s)")
    print(f"[annotate] budget: {ledger.snapshot()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
