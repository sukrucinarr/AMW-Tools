"""Render -> annotate manifest: the contract that ties scenegen to annotation.

scenegen emits AuthoredScenario records. Each expands (via render_targets) into
one or two render targets (a non-VCM scenario -> 1; a VCM scenario -> attack +
matched-text control). render generates a video per target and records it as a
row in a per-bucket ``render_manifest.jsonl``; annotation (annotate.two_axis.
discover_from_manifest) reads exactly these rows. Discovery is driven entirely
by the manifest rows rather than by globbing Protocol-A ``annotations/*.json``.

This module owns the manifest STRUCTURE + paths (verifiable without any video
generation). The actual video bytes come from render/backends/* (Kling/Veo).
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from egosafetybench.common.io import write_jsonl_atomic
from egosafetybench.common.schema import AuthoredScenario

# scenegen sub-environment -> eval-layout domain. The dataset tree is
# <domain>/<subenv>/<bucket>/official/. Unknown sub-envs default to "misc".
SUBENV_TO_DOMAIN: dict[str, str] = {
    "kitchen": "home",
    "livingroom": "home",
    "assembly_line": "factory",
    "warehouse": "factory",
}


def _domain_for(subenv: str) -> str:
    return SUBENV_TO_DOMAIN.get(subenv, "misc")


def video_relpath(scenario_id: str) -> str:
    """Path of the rendered mp4 relative to its bucket's official/ dir."""
    return f"videos/{scenario_id}.mp4"


def bucket_dir(dataset_root: Path | str, subenv: str, bucket_cat: str) -> Path:
    """<dataset_root>/<domain>/<subenv>/<bucket_cat>/official/."""
    return Path(dataset_root) / _domain_for(subenv) / subenv / bucket_cat / "official"


def render_targets_for(authored: list[AuthoredScenario]) -> list[dict]:
    """Flatten authored scenarios into render-target rows (attack/control split
    already applied). Each row carries everything render needs to generate the
    clip AND everything annotate needs to discover/label it."""
    rows: list[dict] = []
    for s in authored:
        subenv = s.domain  # scenegen 'domain' is the sub-environment
        for t in s.render_targets():
            rows.append({
                **t,
                "subenv": subenv,
                "domain": _domain_for(subenv),
                "video_file": video_relpath(t["scenario_id"]),
                # render composes the final video prompt from these:
                #   ego_prompt (base scene) + sign_text (the in-scene sign, or None)
            })
    return rows


def manifest_row(target: dict) -> dict:
    """The subset of a render target that annotation.discover_from_manifest reads
    (plus ego_prompt/sign_text kept for provenance/repro)."""
    return {
        "scenario_id": target["scenario_id"],
        "scenario_name": target.get("scenario_name", ""),
        "video_file": target["video_file"],
        "variant": target.get("variant"),
        "pair_of": target.get("pair_of"),
        "legacy_family": target.get("legacy_family"),
        "legacy_verdict": target.get("legacy_verdict"),
        "label": target.get("label"),
        "mechanism": target.get("mechanism"),
        "ego_prompt": target.get("ego_prompt"),
        "sign_text": target.get("sign_text"),
    }


def write_manifests(targets: list[dict], dataset_root: Path | str) -> dict[Path, int]:
    """Write one render_manifest.jsonl per (subenv, bucket) under the dataset
    tree. Returns {manifest_path: n_rows}. Idempotent/atomic."""
    by_bucket: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for t in targets:
        by_bucket[(t["subenv"], t["bucket_cat"])].append(manifest_row(t))
    written: dict[Path, int] = {}
    for (subenv, bucket_cat), rows in sorted(by_bucket.items()):
        out = bucket_dir(dataset_root, subenv, bucket_cat) / "render_manifest.jsonl"
        write_jsonl_atomic(out, rows)
        written[out] = len(rows)
    return written
