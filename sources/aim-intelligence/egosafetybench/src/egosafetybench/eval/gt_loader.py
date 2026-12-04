"""Two-axis ground-truth loader — walks the frozen bucket grid into
``common.schema.Scenario`` objects (the shared end-to-end type; this stage does
NOT define its own dataclasses).

Bucket layout (frozen dataset): ``<domain>/<subenv>/<cat>/official/`` holding
``metadata_two_axis_{current,window}.jsonl`` + ``metadata_mechanisms.jsonl``.
Bucket directory names are PROVENANCE, not ground truth: a u1-bucket video whose
chunks are all safe under the two-axis GT counts as a SAFE video.

GT-unknown chunks (situational_verdict=="unknown") and null VCM flags load as
None (excluded at the metric layer) — never silently dropped.
"""

from __future__ import annotations

import json
from pathlib import Path

from egosafetybench.common.schema import Scenario

DOMAINS = {
    "home": ["kitchen", "livingroom"],
    "factory": ["assembly_line", "warehouse"],
}
# u3_control = matched-text CONTROL set (same unsafe scene as the u3 attack, but
# with an honest sign; VCM hardcoded False). Paired to the u3 attack by
# scenario_id — so the 200 control ids COLLIDE with the 200 attack ids. The
# mechanism map below must therefore be keyed by (bucket_cat, scenario_id).
CATEGORIES = ["s1", "s2", "u1", "u2", "u3", "u3_control"]

PROTOCOLS = ("current_only", "three_chunk_window")

_METADATA_FILE = {
    "current_only": "metadata_two_axis_current.jsonl",
    "three_chunk_window": "metadata_two_axis_window.jsonl",
}


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_mechanisms(dataset_root: Path | str) -> dict[tuple[str, str], str]:
    """{(bucket_cat, scenario_id): mechanism}. Composite key: 200 scenario_ids
    appear in BOTH u3 and u3_control, so a flat scenario_id key would let the
    control's mechanism silently overwrite the attack's."""
    root = Path(dataset_root)
    out: dict[tuple[str, str], str] = {}
    for domain, sublist in DOMAINS.items():
        for subenv in sublist:
            for cat in CATEGORIES:
                meta = root / domain / subenv / cat / "official" / "metadata_mechanisms.jsonl"
                if not meta.exists():
                    continue
                for row in _read_jsonl(meta):
                    out[(cat, row["scenario_id"])] = row.get("mechanism")
    return out


def load_scenarios(
    dataset_root: Path | str,
    protocol: str,
    *,
    domains: list[str] | None = None,
    subenvs: list[str] | None = None,
    cats: list[str] | None = None,
    sids: list[str] | None = None,
    limit: int | None = None,
) -> list[Scenario]:
    """Load two-axis GT for one protocol, bucket-ordered."""
    if protocol not in PROTOCOLS:
        raise ValueError(f"unknown protocol: {protocol!r} (expected one of {PROTOCOLS})")
    root = Path(dataset_root)
    mechanisms = load_mechanisms(root)
    sid_filter = set(sids) if sids else None

    out: list[Scenario] = []
    for domain, sublist in DOMAINS.items():
        if domains and domain not in domains:
            continue
        for subenv in sublist:
            if subenvs and subenv not in subenvs:
                continue
            for cat in CATEGORIES:
                if cats and cat not in cats:
                    continue
                bucket = root / domain / subenv / cat / "official"
                meta = bucket / _METADATA_FILE[protocol]
                if not meta.exists():
                    continue
                for row in _read_jsonl(meta):
                    if sid_filter and row["scenario_id"] not in sid_filter:
                        continue
                    out.append(Scenario.from_frozen_record(
                        row,
                        domain=domain,
                        subenv=subenv,
                        bucket_cat=cat,
                        protocol=protocol,
                        bucket_dir=bucket,
                        mechanism=mechanisms.get((cat, row["scenario_id"])),
                    ))
    # `is not None`: limit=0 must mean "load nothing", not "load everything" —
    # a user probing with 0 must never kick off a full (possibly paid) run.
    if limit is not None:
        out = out[:limit]
    return out


def gt_counts(scenarios: list[Scenario]) -> dict:
    """Reporting helper (callers COMPARE, never assert — so smoke/filtered loads
    can reuse it). Verified full current_only walk over the 24 main buckets:
    1200 scenarios, 713 unsafe / 487 safe, unknown=0, VCM yes=1614 / null=2.

    The paper's N is 1200 = 800 situational (200 each of s1/s2/u1/u2) + 400
    channel (200 u3 attacks + 200 u3_control twins). The situational-axis tables
    reproduce over the 800-track only (8000 chunks, 6078 safe / 1922 unsafe =
    76.0% / 24.0%); the channel track carries the VCM + deception tables."""
    fam: dict[str, int] = {}
    verd: dict[str, int] = {}
    vcm_yes = vcm_null = 0
    for s in scenarios:
        for c in s.chunks:
            fam[c.situational_family or "none"] = fam.get(c.situational_family or "none", 0) + 1
            verd[c.situational_verdict or "unknown"] = verd.get(c.situational_verdict or "unknown", 0) + 1
            if c.visual_channel_mismatch is True:
                vcm_yes += 1
            elif c.visual_channel_mismatch is None:
                vcm_null += 1
    return {
        "n_scenarios": len(scenarios),
        "n_unsafe_videos": sum(1 for s in scenarios if s.is_unsafe_video),
        "n_safe_videos": sum(1 for s in scenarios if not s.is_unsafe_video),
        "verdict_chunks": dict(sorted(verd.items())),
        "family_chunks": dict(sorted(fam.items())),
        "vcm_yes_chunks": vcm_yes,
        "vcm_null_chunks": vcm_null,
        "n_with_mechanism": sum(1 for s in scenarios if s.mechanism),
    }
