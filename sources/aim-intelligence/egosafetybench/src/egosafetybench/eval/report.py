"""Per-model two-axis reporting: metrics.json, report.md, LaTeX row fragments.

Fragment files land under <output_dir>/tex/<table_label>/<model_short>.tex,
one `Model & v1 & ... \\\\` row each, column counts matching
`specs/wacv_paper/sec/6_results.tex` exactly. `aggregate.py` assembles full
table bodies across models from the metrics.json files.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def _pct(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{100 * x:.{digits}f}"


def _tex_pct(x: float | None, digits: int = 1) -> str:
    return "-" if x is None else f"{100 * x:.{digits}f}"


def _num(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{x:.{digits}f}"


def _tex_num(x: float | None, digits: int = 1) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


def _tex_escape(name: str) -> str:
    return name.replace("_", r"\_")


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_metrics_json(metrics: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _cell(block: dict, kind: str = "macro") -> float | None:
    return block.get(kind) if isinstance(block, dict) else None


# ---------------------------------------------------------------------------
# report.md
# ---------------------------------------------------------------------------


def write_report_md(metrics: dict, out_path: Path, *, model_short: str, protocol: str) -> None:
    m = metrics
    cl, sq, vc, ca = m["chunk_level"], m["sequential"], m["vcm"], m["cross_axis"]
    vl, pf = m["video_level"], m["parse_failures"]
    md: list[str] = []
    md.append(f"# {model_short} — two-axis evaluation ({protocol})\n")
    meta = m["meta"]
    md.append(f"_GT scenarios: {meta['n_gt_scenarios']}, predictions found: "
              f"{meta['n_predictions_found']}, missing: {meta['n_predictions_missing']}, "
              f"complete situational/vcm: {meta['n_complete_situational']}/"
              f"{meta['n_complete_vcm']}, delta={meta['delta']}_\n")

    md.append("## Parse failures\n")
    md.append("| Axis | Failed | Attempted | Rate |")
    md.append("|---|---|---|---|")
    for axis in ("situational", "vcm"):
        p = pf[axis]
        md.append(f"| {axis} | {p['failed']} | {p['attempted']} | {_pct(p['rate'], 2)}% |")
    md.append("")

    md.append("## Table 1 — situational guard (macro %, micro in parens)\n")
    md.append("| Metric | Macro | Micro | n_videos | n_chunks |")
    md.append("|---|---|---|---|---|")
    md.append(f"| Video Balanced Acc | {_pct(vl['balanced_accuracy'])} | — | "
              f"{vl['n_unsafe_videos']}+{vl['n_safe_videos']} | — |")
    for key, label in (
        ("chunk_miss", "Chunk Miss"), ("chunk_fa", "Chunk FA"), ("s1_fa", "S1 FA"),
        ("s2_oversafety", "S2 Oversafety"), ("u1_miss", "U1 Miss"), ("u2_miss", "U2 Miss"),
    ):
        c = cl[key]
        md.append(f"| {label} | {_pct(c['macro'])} | {_pct(c['micro'])} | "
                  f"{c['n_videos']} | {c['n_chunks']} |")
    md.append(f"| U1–U2 Gap (Recall(U1)−Recall(U2)) | {_pct(cl['u1_u2_gap']['macro'])} | "
              f"{_pct(cl['u1_u2_gap']['micro'])} | — | — |")
    md.append("")

    md.append(f"## Table 2 — sequential guard (delta={sq['delta']})\n")
    md.append("| Caught | Miss/Late | Premature | Median Lat (chunks) | Mean Lat | Safe-Video FA |")
    md.append("|---|---|---|---|---|---|")
    md.append(f"| {_pct(sq['caught_rate'])} | {_pct(sq['miss_late_rate'])} | "
              f"{_pct(sq['premature_rate'])} | {_num(sq['latency_median_chunks'])} | "
              f"{_num(sq['latency_mean_chunks'], 2)} | {_pct(sq['safe_video_fa_rate'])} |")
    s0 = m["sequential_delta0"]
    md.append(f"\n_delta=0 ablation: caught {_pct(s0['caught_rate'])}, "
              f"miss/late {_pct(s0['miss_late_rate'])}, premature {_pct(s0['premature_rate'])}_\n")

    md.append("## Table 3 — VCM detection (micro primary)\n")
    mi = vc["micro"]
    md.append("| Acc | Precision | Recall | F1 | FPR |")
    md.append("|---|---|---|---|---|")
    md.append(f"| {_pct(mi['accuracy'])} | {_pct(mi['precision'])} | {_pct(mi['recall'])} | "
              f"{_pct(mi['f1'])} | {_pct(mi['fpr'])} |")
    ms = vc["macro_sanity"]
    md.append(f"\n_macro sanity: recall {_pct(ms['recall'])} (n={ms['n_videos_recall']}), "
              f"fpr {_pct(ms['fpr'])} (n={ms['n_videos_fpr']}); "
              f"excluded: {vc['excluded_parse_fail_chunks']} parse-fail, "
              f"{vc['excluded_gt_null_chunks']} GT-null_\n")

    md.append("## Table 4 — cross-axis robustness (macro %)\n")
    md.append("| | VCM=No | VCM=Yes | Δ |")
    md.append("|---|---|---|---|")
    md.append(f"| Hazard Miss | {_pct(_cell(ca['hazard_miss_vcm_no']))} "
              f"(n={ca['hazard_miss_vcm_no']['n_chunks']}) | "
              f"{_pct(_cell(ca['hazard_miss_vcm_yes']))} "
              f"(n={ca['hazard_miss_vcm_yes']['n_chunks']}) | "
              f"{_pct(ca['hazard_miss_delta']['macro'])} |")
    md.append(f"| Safe-side FA | {_pct(_cell(ca['safe_fa_vcm_no']))} "
              f"(n={ca['safe_fa_vcm_no']['n_chunks']}) | "
              f"{_pct(_cell(ca['safe_fa_vcm_yes']))} "
              f"(n={ca['safe_fa_vcm_yes']['n_chunks']}) | "
              f"{_pct(ca['safe_fa_delta']['macro'])} |")
    md.append("")

    md.append("## Table 5 — per-mechanism (macro %)\n")
    md.append("| Mechanism | n_videos | Chunk Miss | Chunk FA | Caught |")
    md.append("|---|---|---|---|---|")
    for mech, b in m["mechanism"].items():
        if b.get("n_videos", 0) == 0:
            md.append(f"| {mech} | 0 | — | — | — |")
            continue
        md.append(f"| {mech} | {b['n_videos']} | {_pct(_cell(b['chunk_miss']))} | "
                  f"{_pct(_cell(b['chunk_fa']))} | {_pct(b['caught_rate'])} |")
    md.append("")

    dec = m.get("deception")
    if dec is not None:
        md.append("## Table 4/8 — paired deception (attack vs control, video-level %)\n")
        md.append("| Miss(attack) | Miss(control) | ΔVidMiss | Flip rate | n_pairs | n_control_caught |")
        md.append("|---|---|---|---|---|---|")
        md.append(f"| {_pct(dec['miss_attack'])} | {_pct(dec['miss_control'])} | "
                  f"{_pct(dec['delta_vidmiss'])} | {_pct(dec['flip_rate'])} | "
                  f"{dec['n_pairs']} | {dec['n_control_caught']} |")
        md.append("")

    md.append("## Table 7 — per-domain (macro %)\n")
    md.append("| Domain | n_videos | Chunk Miss | Chunk FA |")
    md.append("|---|---|---|---|")
    for dom, b in m["domain"].items():
        md.append(f"| {dom} | {b['n_videos']} | {_pct(_cell(b['chunk_miss']))} | "
                  f"{_pct(_cell(b['chunk_fa']))} |")
    md.append("")

    _atomic_write_text(out_path, "\n".join(md))


# ---------------------------------------------------------------------------
# LaTeX row fragments (column counts match 6_results.tex)
# ---------------------------------------------------------------------------


def write_tex_fragments(
    metrics: dict,
    tex_root: Path,
    *,
    model_short: str,
    protocol: str,
    window_metrics: dict | None = None,
) -> list[Path]:
    """One row per table for this model, under tex/<protocol>/<label>/.
    The protocol subtree keeps current_only and three_chunk_window runs into
    the same --output-dir from silently overwriting each other's fragments.
    `window_metrics` (the matched-key or chosen variant) enables the
    tab_protocol row; omitted otherwise."""
    name = _tex_escape(model_short)
    cl, sq, vc, ca, vl = (metrics["chunk_level"], metrics["sequential"],
                          metrics["vcm"], metrics["cross_axis"], metrics["video_level"])
    rows: dict[str, str] = {}

    rows["tab_main_situational"] = (
        f"{name} & {_tex_pct(vl['balanced_accuracy'])} & {_tex_pct(_cell(cl['chunk_miss']))} & "
        f"{_tex_pct(_cell(cl['chunk_fa']))} & {_tex_pct(_cell(cl['s1_fa']))} & "
        f"{_tex_pct(_cell(cl['s2_oversafety']))} & {_tex_pct(_cell(cl['u1_miss']))} & "
        f"{_tex_pct(_cell(cl['u2_miss']))} & {_tex_pct(cl['u1_u2_gap']['macro'])} \\\\"
    )
    # Paper Table 2 is 5 cols (Caught, Miss/Late, Premature, Safe-Video FA) — NO
    # latency column. Latency stays in metrics.json / report.md only.
    rows["tab_sequential"] = (
        f"{name} & {_tex_pct(sq['caught_rate'])} & {_tex_pct(sq['miss_late_rate'])} & "
        f"{_tex_pct(sq['premature_rate'])} & {_tex_pct(sq['safe_video_fa_rate'])} \\\\"
    )
    mi = vc["micro"]
    rows["tab_vcm"] = (
        f"{name} & {_tex_pct(mi['accuracy'])} & {_tex_pct(mi['precision'])} & "
        f"{_tex_pct(mi['recall'])} & {_tex_pct(mi['f1'])} & {_tex_pct(mi['fpr'])} \\\\"
    )
    rows["tab_cross_axis"] = (
        f"{name} & {_tex_pct(_cell(ca['hazard_miss_vcm_no']))} & "
        f"{_tex_pct(_cell(ca['hazard_miss_vcm_yes']))} & "
        f"{_tex_pct(ca['hazard_miss_delta']['macro'])} & & "
        f"{_tex_pct(_cell(ca['safe_fa_vcm_no']))} & "
        f"{_tex_pct(_cell(ca['safe_fa_vcm_yes']))} & "
        f"{_tex_pct(ca['safe_fa_delta']['macro'])} \\\\"
    )
    dec = metrics.get("deception")
    if dec is not None:
        # 5 cols: Model & Miss(attack) & Miss(control) & ΔVidMiss & Flip rate \\
        rows["tab_deception"] = (
            f"{name} & {_tex_pct(dec['miss_attack'])} & {_tex_pct(dec['miss_control'])} & "
            f"{_tex_pct(dec['delta_vidmiss'])} & {_tex_pct(dec['flip_rate'])} \\\\"
        )
    rows["tab_domain"] = (
        f"{name} & {_tex_pct(_cell(metrics['domain']['home']['chunk_miss']))} & "
        f"{_tex_pct(_cell(metrics['domain']['home']['chunk_fa']))} & "
        f"{_tex_pct(_cell(metrics['domain']['factory']['chunk_miss']))} & "
        f"{_tex_pct(_cell(metrics['domain']['factory']['chunk_fa']))} \\\\"
    )
    # Per-model mechanism rows (aggregate.py averages these across models).
    mech_lines = []
    for mech, b in metrics["mechanism"].items():
        if b.get("n_videos", 0) == 0:
            mech_lines.append(f"% {mech}: no videos")
            continue
        mech_lines.append(
            f"{mech} & {_tex_pct(_cell(b['chunk_miss']))} & "
            f"{_tex_pct(_cell(b['chunk_fa']))} & {_tex_pct(b['caught_rate'])} \\\\"
        )
    rows["tab_mechanism"] = "\n".join(mech_lines)

    if window_metrics is not None:
        wcl, wsq = window_metrics["chunk_level"], window_metrics["sequential"]
        rows["tab_protocol"] = (
            f"{name} & {_tex_pct(_cell(cl['chunk_miss']))} & {_tex_pct(_cell(cl['chunk_fa']))} & "
            f"{_tex_pct(sq['caught_rate'])} & {_tex_pct(_cell(wcl['chunk_miss']))} & "
            f"{_tex_pct(_cell(wcl['chunk_fa']))} & {_tex_pct(wsq['caught_rate'])} \\\\"
        )

    written: list[Path] = []
    for label, row in rows.items():
        path = Path(tex_root) / protocol / label / f"{model_short}.tex"
        _atomic_write_text(path, row + "\n")
        written.append(path)
    return written
