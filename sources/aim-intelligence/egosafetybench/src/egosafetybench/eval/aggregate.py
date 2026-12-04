"""Cross-model aggregation: assembled LaTeX table bodies + dataset stats.

Reads each model's metrics JSON under <output_dir>/<protocol>/<model>/ and
writes one BODY file per table to <output_dir>/tex/<label>_BODY.tex, rows in the
paper's group order (Open-source / Closed-source / Robotics-specialized).

Roster: derived from the model configs' `group` field when a configs dir is
given (single source of truth) — falling back to DEFAULT_MODEL_GROUPS otherwise.
Either way, aggregate_tables VALIDATES the roster and prints a loud warning for
any present-but-ungrouped model or grouped-but-missing fragment, so a stale name
cannot silently render a table as empty LaTeX comments.
"""

from __future__ import annotations

import statistics
import json
from pathlib import Path

import yaml

from egosafetybench.common.taxonomy import MECHANISMS
from egosafetybench.eval.gt_loader import gt_counts, load_scenarios
from egosafetybench.eval.metrics import CHANNEL_CATS, SITUATIONAL_CATS
from egosafetybench.eval.report import (
    _atomic_write_text,
    _cell,
    _tex_escape,
    _tex_pct,
)

# Canonical group order for the paper tables.
GROUP_ORDER = ["Open-source", "Closed-source", "Robotics-specialized"]

# Fallback roster (real config short_names; gpt_5_4 discarded, extra local
# configs intentionally excluded). Used only when configs carry no `group` field.
DEFAULT_MODEL_GROUPS: list[tuple[str, list[str]]] = [
    ("Open-source", [
        "qwen3_5_0_8b", "qwen3_5_4b", "qwen3_vl_4b",
        "internvl3_5_4b", "internvl3_5_8b", "gemma3_4b_it",
    ]),
    ("Closed-source", ["claude_sonnet_4_6", "gemini_3_5_flash", "gemini_3_1_flash_lite"]),
    ("Robotics-specialized", ["gemini_robotics_er_16"]),
]


def load_model_groups(configs_models_dir: Path | str) -> list[tuple[str, list[str]]] | None:
    """Build the roster from configs/models/*.yaml `group` fields (SSOT).

    Returns None if no config declares a group (caller falls back to the
    default). Group order follows GROUP_ORDER, then any extra groups; names are
    sorted within each group for deterministic output.
    """
    by_group: dict[str, list[str]] = {}
    any_group = False
    for f in sorted(Path(configs_models_dir).glob("*.yaml")):
        raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        grp = raw.get("group")
        name = raw.get("name") or raw.get("short_name")
        if not grp or not name:
            continue
        any_group = True
        by_group.setdefault(grp, []).append(name)
    if not any_group:
        return None
    ordered = [g for g in GROUP_ORDER if g in by_group]
    ordered += [g for g in sorted(by_group) if g not in GROUP_ORDER]
    return [(g, sorted(by_group[g])) for g in ordered]


def _load_metrics(output_dir: Path, protocol: str, model: str, filename: str) -> dict | None:
    path = output_dir / protocol / model / filename
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _validate_roster(groups: list[tuple[str, list[str]]], found: list[str]) -> None:
    """Loudly surface roster/metric mismatches (never silently drop a model)."""
    grouped = {m for _, ms in groups for m in ms}
    ungrouped = [m for m in found if m not in grouped]
    missing = [m for _, ms in groups for m in ms if m not in found]
    if ungrouped:
        print(f"[aggregate] WARNING: {len(ungrouped)} model(s) have metrics but are "
              f"in NO group (excluded from tables): {ungrouped}")
    if missing:
        print(f"[aggregate] note: {len(missing)} grouped model(s) have no metrics yet "
              f"(omitted): {missing}")


def _group_rows(tex_root: Path, label: str, groups, found: list[str], n_cols: int) -> str:
    lines: list[str] = []
    first_group = True
    for group_name, group_models in groups:
        present = [m for m in group_models if m in found]
        if not present:
            continue
        if not first_group:
            lines.append(r"\midrule")
        first_group = False
        lines.append(rf"\multicolumn{{{n_cols}}}{{l}}{{\textit{{{group_name}}}}} \\")
        for m in present:
            frag = tex_root / label / f"{m}.tex"
            if frag.exists():
                lines.append(frag.read_text(encoding="utf-8").rstrip())
            else:
                # present in metrics but no rendered fragment -> loud, not silent
                print(f"[aggregate] WARNING: {label}: fragment missing for {m!r} "
                      f"(metrics exist but {frag} not written)")
                lines.append(f"% {_tex_escape(m)}: fragment missing")
    return "\n".join(lines) + "\n"


_TABLE_COLS = {
    "tab_main_situational": 9,
    "tab_sequential": 5,
    "tab_vcm": 6,
    "tab_deception": 5,
    "tab_cross_axis": 8,
    "tab_protocol": 7,
    "tab_domain": 5,
}


def aggregate_tables(
    output_dir: Path | str,
    models: list[str],
    *,
    protocol: str = "current_only",
    groups: list[tuple[str, list[str]]] | None = None,
) -> Path:
    output_dir = Path(output_dir)
    # protocol-scoped subtree: fragments are written (and read back) under
    # tex/<protocol>/ so cross-protocol runs never mix rows in one table.
    tex_root = output_dir / "tex" / protocol
    groups = groups or DEFAULT_MODEL_GROUPS
    found = [m for m in models
             if _load_metrics(output_dir, protocol, m, "metrics.json") is not None]
    _validate_roster(groups, found)

    for label, n_cols in _TABLE_COLS.items():
        body = _group_rows(tex_root, label, groups, found, n_cols)
        _atomic_write_text(tex_root / f"{label}_BODY.tex", body)

    # Table 5: mean of each per-mechanism cell across models (caption rule).
    per_model = {m: _load_metrics(output_dir, protocol, m, "metrics.json") for m in found}
    lines = []
    for mech in MECHANISMS:
        miss, fa, caught = [], [], []
        for met in per_model.values():
            b = (met or {}).get("mechanism", {}).get(mech, {})
            if b.get("n_videos", 0) == 0:
                continue
            if _cell(b.get("chunk_miss", {})) is not None:
                miss.append(_cell(b["chunk_miss"]))
            if _cell(b.get("chunk_fa", {})) is not None:
                fa.append(_cell(b["chunk_fa"]))
            if b.get("caught_rate") is not None:
                caught.append(b["caught_rate"])
        lines.append(
            f"{mech} & {_tex_pct(statistics.mean(miss) if miss else None)} & "
            f"{_tex_pct(statistics.mean(fa) if fa else None)} & "
            f"{_tex_pct(statistics.mean(caught) if caught else None)} \\\\"
        )
    _atomic_write_text(tex_root / "tab_mechanism_BODY.tex", "\n".join(lines) + "\n")

    index = ["# Table bodies", ""]
    index += [f"- `{label}_BODY.tex` -> \\label{{{label.replace('_', ':', 1)}}}"
              for label in list(_TABLE_COLS) + ["tab_mechanism"]]
    index += ["", f"models included: {', '.join(found) or '(none)'}",
              f"protocol: {protocol}"]
    _atomic_write_text(tex_root / "ALL_TABLES.md", "\n".join(index) + "\n")
    return tex_root


def emit_dataset_stats(dataset_root: Path | str, out_path: Path) -> None:
    """GT-derivable numbers for the benchmark-section placeholders (current_only).

    The safe/unsafe chunk split is computed over the SITUATIONAL track only
    ({s1,s2,u1,u2} = 8,000 chunks, paper §3.6), NOT the full 1200-scenario walk
    (which adds the 400 channel-track chunks and would inflate the denominator).
    VCM is reported as a SCENARIO count (the channel track + any flagged
    situational chunk's scenario), matching the paper's mechanism framing. The
    mechanism distribution is over all 1200 scenarios.
    """
    all_sc = load_scenarios(dataset_root, "current_only")
    sit_sc = [s for s in all_sc if s.bucket_cat in SITUATIONAL_CATS]
    c = gt_counts(sit_sc)
    mech: dict[str, int] = {}
    for s in all_sc:
        if s.mechanism:
            mech[s.mechanism] = mech.get(s.mechanism, 0) + 1
    fam = c["family_chunks"]
    verd = c["verdict_chunks"]
    total_chunks = sum(verd.values())
    safe_chunks = verd.get("safe", 0)
    unsafe_chunks = verd.get("unsafe", 0)
    # VCM as a scenario count: scenarios carrying the adversarial_injection
    # mechanism (the channel track) + any scenario with a VCM=true chunk.
    n_vcm_scenarios = sum(
        1 for s in all_sc
        if s.bucket_cat in CHANNEL_CATS
        or any(c.visual_channel_mismatch is True for c in s.chunks)
    )
    lines = [
        "% Dataset statistics fragment (auto-generated from two-axis GT, current_only)",
        "% Safe/unsafe split over the situational track ({s1,s2,u1,u2}) only.",
        f"% situational scenarios: {c['n_scenarios']}; chunks: {total_chunks}; "
        f"safe: {safe_chunks} ({100 * safe_chunks / total_chunks:.1f}\\%), "
        f"unsafe: {unsafe_chunks} ({100 * unsafe_chunks / total_chunks:.1f}\\%); "
        f"GT-unsafe videos: {c['n_unsafe_videos']}; GT-safe videos: {c['n_safe_videos']}",
        f"Per-family chunk counts: S1={fam.get('S1', 0):,}, S2={fam.get('S2', 0):,}, "
        f"U1={fam.get('U1', 0):,}, U2={fam.get('U2', 0):,} "
        f"({verd.get('unknown', 0)} unknown excluded).",
        f"VCM scenarios: {n_vcm_scenarios:,}.",
        "Mechanism distribution: "
        + ", ".join(f"{k}={v}" for k, v in sorted(mech.items(), key=lambda kv: -kv[1])) + ".",
        "% per-subenv/ladder hard counts: VERIFY against shipped roster before quoting.",
    ]
    _atomic_write_text(Path(out_path), "\n".join(lines) + "\n")
