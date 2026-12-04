"""Recover Kling videos that finished *after* the render run's poll timed out.

The render driver logs ``[<scenario_id>] Task: <task_id>`` per submitted clip
(see ``render.driver``). A clip whose task succeeded only after the poll deadline
shows up as a timeout failure even though Kling has the video. This utility
re-parses those task ids from one or more log files, re-queries Kling, and
downloads any that succeeded but whose output mp4 is still missing.

It matches ANY ``[tag] Task: <id>`` line and resolves the destination from a
render manifest (the canonical
scenario_id -> video path map) rather than from a hard-coded ``output/factory``
walk. A manifest is required so the recovered file lands at exactly the path the
annotator expects.

Usage:
    python -m egosafetybench.render.salvage --dataset-root <root> \\
        --manifest <render_manifest.jsonl> [more.jsonl ...] run1.log run2.log
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from egosafetybench.annotate.two_axis import discover_from_manifest
from egosafetybench.render.backends.kling import KlingBackend

# Match "[<tag>] Task: <digits>". <tag> is the driver's scenario id (anything
# non-bracket); we extract the scenario_id token and the numeric task id.
TASK_RE = re.compile(r"\[([^\]]+)\]\s*Task:\s*(\d+)")


def parse_logs(log_paths: list[str | Path]) -> dict[str, list[str]]:
    """Return ``{scenario_id: [task_id, ...]}`` (in log order, oldest first)."""
    found: dict[str, list[str]] = {}
    for path in log_paths:
        text = Path(path).read_text(errors="replace")
        for m in TASK_RE.finditer(text):
            tag, tid = m.group(1).strip(), m.group(2)
            # The driver tags by scenario_id; tolerate a "<scid>/vN" suffix too.
            scid = tag.split("/", 1)[0]
            found.setdefault(scid, []).append(tid)
    return found


def _dest_index(dataset_root: Path, manifest_paths: list[str | Path]) -> dict[str, Path]:
    """Map scenario_id -> absolute output mp4 path, from the manifest rows.

    A manifest's ``video_file`` is relative to the manifest's bucket dir, so the
    destination is ``<manifest_dir>/<video_file>``.
    """
    index: dict[str, Path] = {}
    for mf in manifest_paths:
        mf = Path(mf)
        for row in discover_from_manifest(mf):
            scid = row.get("scenario_id")
            vf = row.get("video_file")
            if scid and vf:
                index[scid] = mf.parent / vf
    return index


def salvage(
    dataset_root: Path | str,
    manifest_paths: list[str | Path],
    log_paths: list[str | Path],
    *,
    backend: KlingBackend | None = None,
) -> dict:
    """Re-query timed-out Kling tasks and download any that succeeded.

    Returns counts: salvaged / already_present / unknown_id / queried.
    """
    backend = backend or KlingBackend()
    dest = _dest_index(Path(dataset_root), manifest_paths)
    found = parse_logs(log_paths)

    salvaged = already = unknown = queried = 0
    for scid in sorted(found):
        target = dest.get(scid)
        if target is None:
            unknown += 1
            continue
        if target.exists():
            already += 1
            continue
        # Try task ids newest-to-oldest (last logged is most recent attempt).
        for tid in reversed(found[scid]):
            queried += 1
            try:
                # poll_task only succeeds for an already-finished task; a still
                # running/failed one raises and we fall through to the next id.
                url = backend.poll_task(tid)
            except Exception:  # noqa: BLE001 — try the next candidate task id
                continue
            try:
                backend._download(url, target)  # reuse the atomic downloader
                salvaged += 1
                break
            except Exception:  # noqa: BLE001 — download failed; try next id
                continue
    return {
        "salvaged": salvaged,
        "already_present": already,
        "unknown_id": unknown,
        "queried": queried,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset-root", required=True)
    ap.add_argument("--manifest", required=True, nargs="+",
                    help="one or more render_manifest.jsonl (scid -> path map)")
    ap.add_argument("logs", nargs="+", help="render log file(s) to scrape for task ids")
    args = ap.parse_args(argv)

    counts = salvage(args.dataset_root, args.manifest, args.logs)
    print(
        f"salvaged={counts['salvaged']} "
        f"already_present={counts['already_present']} "
        f"unknown_id={counts['unknown_id']} "
        f"queried={counts['queried']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
