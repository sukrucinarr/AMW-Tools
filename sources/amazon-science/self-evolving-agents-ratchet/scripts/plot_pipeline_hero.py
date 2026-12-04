# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Render the Ratchet pipeline hero figure for the paper.

Single-page diagram with three horizontal bands:

  * INFERENCE  (per task)    Task → Router → Solver → Grader → Capsule
  * MEMORY     (persistent)  Skill Bank, Meta-Skill Bank, Evidence Log
  * REFLECTION (per round)   Critic → Synthesizer → Curator; (cadence) MetaSynth

Solid arrows show data flow between components; dashed arrows show
memory reads / writes. The figure is readable end-to-end without the
paper's caption — components are labelled, the loop cadence is
annotated, and the colour bands carry the perception / memory /
reflection split at a glance.

Writes ``results/figures/pipeline_hero.{png,pdf}`` so we get a
rasterised preview + a vector version for the paper build.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.rcParams['pdf.fonttype'] = 42
matplotlib.rcParams['ps.fonttype'] = 42
matplotlib.rcParams['text.usetex'] = True
matplotlib.rcParams['font.family'] = 'serif'
matplotlib.rcParams['font.serif'] = ['Computer Modern Roman']
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


# ------------------------------------------------------------- palette


# Picked for print safety: muted, distinct under greyscale, colour-blind
# friendly (Okabe-Ito). All three bands share the same saturation /
# pastel-fill pattern so they read as sibling groups — blue for
# inference, gold for memory, green for reflection.
BAND_COLORS = {
    "inference": "#D6EAF3",   # pale blue
    "memory": "#FCF2D3",      # pale gold
    "reflection": "#DDEEDB",  # pale green
}
BAND_EDGES = {
    "inference": "#2C7FB8",
    "memory": "#C49A2C",
    "reflection": "#3E8E55",
}
BOX_FACE = {
    "inference": "#2C7FB8",
    "memory": "#C49A2C",
    "reflection": "#3E8E55",
}
TEXT_ON_DARK = "white"
TEXT_ON_LIGHT = "#111"
ARROW_COLOR = "#222"
DASHED_COLOR = "#555"


# ---------------------------------------------------------- primitives


def _rounded_box(
    ax, x, y, w, h, face, edge, text, *,
    subtext: str | None = None,
    text_color: str = TEXT_ON_DARK,
    font_size: float = 11,
    sub_size: float = 9.5,
) -> tuple[float, float]:
    """Draw a rounded rectangle with a primary label and an optional
    sub-label. Returns the box centre for use as an arrow anchor.

    Label / sub-label are stacked with generous line-spacing so the
    title reads as a heading and the subtext as a caption, not as
    two crowded lines of equivalent weight.
    """
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.08",
        linewidth=1.4,
        facecolor=face,
        edgecolor=edge,
        zorder=3,
    )
    ax.add_patch(box)
    cx, cy = x + w / 2, y + h / 2
    if subtext:
        # Half-height of the line-pair in data units. Title sits
        # ABOVE this; subtext BELOW. A multi-line subtext (with
        # embedded ``\n``) centres its own block vertically.
        gap = 0.18
        ax.text(
            cx, cy + gap, text,
            ha="center", va="center",
            fontsize=font_size, fontweight="bold",
            color=text_color, zorder=4,
        )
        ax.text(
            cx, cy - gap, subtext,
            ha="center", va="center",
            fontsize=sub_size, fontstyle="italic",
            color=text_color, zorder=4,
            linespacing=1.35,
        )
    else:
        ax.text(
            cx, cy, text,
            ha="center", va="center",
            fontsize=font_size, fontweight="bold",
            color=text_color, zorder=4,
        )
    return cx, cy


def _band(
    ax, x, y, w, h, face, edge, label: str, sublabel: str,
) -> None:
    """A coloured horizontal band behind a row of boxes. Band title
    sits as a floating label ABOVE the band's top edge so it never
    fights component boxes for space. ``aspect=equal`` on the axes
    makes text honour the ylim coordinates directly — we rely on
    that for consistent sizing."""
    band = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.12",
        linewidth=1.0,
        facecolor=face,
        edgecolor=edge,
        alpha=0.55,
        zorder=1,
    )
    ax.add_patch(band)
    # Floating title (role + cadence) placed just above the band's
    # top edge — close enough to read as the band's own title rather
    # than a free-floating annotation. ROLE bold + coloured; cadence
    # lighter italic.
    ty = y + h + 0.2
    ax.text(
        x + 0.3, ty, label,
        ha="left", va="center",
        fontsize=11, fontweight="bold",
        color=edge, zorder=4,
    )
    ax.text(
        x + 0.3 + 1.6, ty, sublabel,
        ha="left", va="center",
        fontsize=9, fontstyle="italic",
        color=edge, zorder=4,
    )


def _arrow(
    ax, src, dst, *,
    color=ARROW_COLOR, style="-", lw=1.3, rad=0.0,
    label: str | None = None, label_offset=(0.0, 0.12),
    label_size: float = 8.5,
) -> None:
    connectionstyle = f"arc3,rad={rad}"
    arrow = FancyArrowPatch(
        src, dst,
        arrowstyle="-|>",
        mutation_scale=14,
        linewidth=lw,
        color=color,
        linestyle=style,
        connectionstyle=connectionstyle,
        zorder=5,
    )
    ax.add_patch(arrow)
    if label:
        mx = (src[0] + dst[0]) / 2 + label_offset[0]
        my = (src[1] + dst[1]) / 2 + label_offset[1]
        ax.text(
            mx, my, label,
            ha="center", va="center",
            fontsize=label_size, color=color,
            bbox=dict(
                boxstyle="round,pad=0.25",
                facecolor="white",
                edgecolor="#CCC",
                linewidth=0.5,
                alpha=0.97,
            ),
            zorder=6,
        )


# ----------------------------------------------------------- drawing


def draw(fig_path_png: Path, fig_path_pdf: Path) -> None:
    fig, ax = plt.subplots(figsize=(14.5, 8.2))
    ax.set_xlim(0, 14.5)
    # ylim stops at 8.0 (not the full figsize 8.2) so the INFERENCE
    # band's top — placed near y=7.6 — maps near the top of the
    # axis region. The residual 0.2 of fig height goes to the title
    # + subtitle block above.
    ax.set_ylim(0, 8.0)
    ax.set_aspect("equal")
    ax.axis("off")

    # --- bands (background panels) --------------------------------
    # Bands with floating titles just above each band's top edge.
    # Layout shifted up so the inference band snugs under the figure
    # title and the reflection band lifts off the legend strip.
    #   reflection  (0.5..2.6)    title just above at 2.8
    #   memory      (3.2..5.1)    title just above at 5.3
    #   inference   (5.7..7.6)    title just above at 7.8
    band_x = 0.25
    band_w = 14.0
    _band(
        ax, band_x, 5.7, band_w, 1.9,
        BAND_COLORS["inference"], BAND_EDGES["inference"],
        "INFERENCE",
        "per task · solves the problem",
    )
    _band(
        ax, band_x, 3.2, band_w, 1.9,
        BAND_COLORS["memory"], BAND_EDGES["memory"],
        "MEMORY",
        "persistent · append-only · shared across rounds",
    )
    _band(
        ax, band_x, 0.5, band_w, 2.1,
        BAND_COLORS["reflection"], BAND_EDGES["reflection"],
        "REFLECTION",
        "per round · writes new skills, curates the bank",
    )

    # --- inference row ---------------------------------------------
    # Task, Router, Solver, Grader, Capsule — small intro box for
    # Task, fatter for the three agents. All boxes sit to the right
    # of the 1.5-wide band-label gutter.
    y_inf = 6.2
    h_inf = 1.05
    face_i, edge_i = BOX_FACE["inference"], BAND_EDGES["inference"]
    task = _rounded_box(
        ax, 2.25, y_inf, 1.35, h_inf, "#7FA8C4", edge_i,
        "Task",
        subtext="benchmark item",
        text_color=TEXT_ON_LIGHT,
    )
    router = _rounded_box(
        ax, 4.25, y_inf, 1.85, h_inf, face_i, edge_i,
        "Router",
        subtext="LLM picks 0 or 1 skill",
    )
    solver = _rounded_box(
        ax, 6.85, y_inf, 1.85, h_inf, face_i, edge_i,
        "Solver",
        subtext="LLM + skill → code",
    )
    grader = _rounded_box(
        ax, 9.45, y_inf, 1.85, h_inf, face_i, edge_i,
        "Grader",
        subtext="outcome: pass / fail",
    )
    capsule = _rounded_box(
        ax, 12.05, y_inf, 2.05, h_inf, "#7FA8C4", edge_i,
        "Capsule",
        subtext="(task, skill, outcome)",
        text_color=TEXT_ON_LIGHT,
    )

    # Inference flow arrows. Straight, bold. Offsets approximate the
    # right/left edges of each box (half-widths above).
    _arrow(ax, (task[0] + 0.68, task[1]), (router[0] - 0.93, router[1]))
    _arrow(ax, (router[0] + 0.93, router[1]), (solver[0] - 0.93, solver[1]))
    _arrow(ax, (solver[0] + 0.93, solver[1]), (grader[0] - 0.93, grader[1]))
    _arrow(ax, (grader[0] + 0.93, grader[1]), (capsule[0] - 1.03, capsule[1]))

    # --- memory row ------------------------------------------------
    y_mem = 3.5
    h_mem = 1.25
    face_m, edge_m = BOX_FACE["memory"], BAND_EDGES["memory"]
    skill_bank = _rounded_box(
        ax, 2.25, y_mem, 3.55, h_mem, face_m, edge_m,
        "Skill Bank",
        subtext="ACTIVE + DEPRECATED · never deletes",
    )
    meta_bank = _rounded_box(
        ax, 6.3, y_mem, 3.55, h_mem, face_m, edge_m,
        "Meta-Skill Bank",
        subtext="one ACTIVE · authoring prior",
    )
    evidence = _rounded_box(
        ax, 10.4, y_mem, 3.7, h_mem, face_m, edge_m,
        "Evidence Log",
        subtext="Capsules + Verdicts · append-only",
    )

    # --- reflection row --------------------------------------------
    y_ref = 0.85
    h_ref = 1.35
    face_r, edge_r = BOX_FACE["reflection"], BAND_EDGES["reflection"]
    critic = _rounded_box(
        ax, 2.25, y_ref, 2.2, h_ref, face_r, edge_r,
        "Critic",
        subtext="capsule → verdict\n(helped/hurt · pattern)",
    )
    synth = _rounded_box(
        ax, 5.0, y_ref, 3.0, h_ref, face_r, edge_r,
        "Synthesizer",
        subtext="cluster-by-pattern (canonicalised)\n→ new skill",
    )
    curator = _rounded_box(
        ax, 8.55, y_ref, 2.3, h_ref, face_r, edge_r,
        "Curator",
        subtext="retire if\ncontribution $< \\theta$",
    )
    meta = _rounded_box(
        ax, 11.4, y_ref, 2.7, h_ref, "#67B27C", edge_r,
        "Meta-Synth",
        subtext="every N rounds\nrewrites schema / prior",
    )

    # Reflection flow arrows (Critic → Synthesizer; Synthesizer → Curator).
    # Box half-widths: critic=1.1, synth=1.5, curator=1.15, meta=1.35.
    _arrow(
        ax, (critic[0] + 1.1, critic[1]),
        (synth[0] - 1.5, synth[1]),
        label="verdict",
        label_offset=(0.0, 0.2),
    )
    # No Synth → Curator edge: Synthesizer and Curator both operate
    # on the Skill Bank within a round, but they don't pass data
    # through each other — Synth adds, Curator retires, both via
    # their own dashed edges to the bank. Adding a direct arrow
    # here would either break the "solid=data / dashed=memory"
    # legend contract or lie about the data flow.

    # --- cross-band arrows -----------------------------------------
    # Dashed = memory read/write. Routed through the memory band's
    # top edge (y=4.8) / bottom edge (y=3.55) so arrows don't clip
    # through component boxes.
    # Label placement rule: keep label_offset=(0, 0) so the label
    # sits at the arrow midpoint — which lands mid-gap between bands
    # (y≈5.2 for inference-memory, y≈2.7 for memory-reflection).
    # Band titles sit at the TOP of each gap so the two don't collide.
    # Cross-band arrow labels centre on their arc midpoints — the
    # band sublabels above are short enough that they don't reach
    # the label x-ranges, so no vertical offsets are needed.
    # Router → Skill Bank (read list) and Skill Bank → Solver (selected
    # skill flows into the solver prompt as payload on the Router→Solver
    # data-flow edge; the dashed edge here shows the memory READ).
    # Label pulled toward the arrow START (Router end) so it sits
    # directly under the Router box, away from the MEMORY band
    # sublabel that runs along the TOP of the gap.
    _arrow(
        ax, (router[0] - 0.4, y_inf),
        (skill_bank[0] + 0.5, y_mem + h_mem),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.15,
        label="read bank",
        label_offset=(0.0, 0.4),
    )
    _arrow(
        ax, (skill_bank[0] + 1.3, y_mem + h_mem),
        (solver[0] - 0.3, y_inf),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.15,
        label="chosen skill",
        label_offset=(0.5, 0.0),
    )

    # Capsule → Evidence Log (write).
    _arrow(
        ax, (capsule[0], y_inf),
        (evidence[0] + 0.3, y_mem + h_mem),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=-0.05,
        label="write",
        label_offset=(0.0, 0.0),
    )

    # Memory → Reflection arrows. Labels centre on arc midpoints
    # (no offset) since the REFLECTION band title is short enough
    # to stay out of their x-range.
    # Evidence Log → Critic (reads capsules).
    _arrow(
        ax, (evidence[0] - 0.2, y_mem),
        (critic[0] + 0.5, y_ref + h_ref),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.1,
        label="capsules",
        # Pulled toward the Critic end of the arrow (dst side): the
        # src→dst vector roughly points down-left, so label_offset
        # moves left + down from the midpoint.
        label_offset=(-3.4, -0.45),
    )
    # Evidence Log → Synthesizer (reads verdicts).
    _arrow(
        ax, (evidence[0] - 0.2, y_mem),
        (synth[0] + 0.8, y_ref + h_ref),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.15,
        label="verdicts",
        label_offset=(-1.8, -0.45),
    )
    # Meta-Skill Bank → Synthesizer (authoring guidance / schema
    # lock). The Synthesizer — NOT the Solver — reads the active
    # meta-skill to author new skills against the current schema.
    _arrow(
        ax, (meta_bank[0] - 0.8, y_mem),
        (synth[0] - 0.3, y_ref + h_ref),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=-0.1,
        label="authoring",
        label_offset=(0.1, -0.05),
    )

    # Synthesizer → Skill Bank (write new skill). Label pushed up
    # (toward the Skill Bank end of the arc) to clear the
    # REFLECTION band sublabel on the top-left of this gap.
    _arrow(
        ax, (synth[0] - 0.8, y_ref + h_ref),
        (skill_bank[0], y_mem),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=-0.15,
        label="new skill",
        label_offset=(-0.2, 0.2),
    )
    # Curator → Skill Bank (retire). Label slid toward the Skill
    # Bank end of the arrow so it clears the "authoring" and
    # "capsules" labels clustered near the arrow's midpoint.
    _arrow(
        ax, (curator[0], y_ref + h_ref),
        (skill_bank[0] + 1.0, y_mem),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.15,
        label="retire",
        label_offset=(0.9, 0.1),
    )

    # Meta-Synth reads verdicts (from Evidence Log) and writes Meta-Skill.
    _arrow(
        ax, (evidence[0] + 1.3, y_mem),
        (meta[0], y_ref + h_ref),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=-0.15,
        label="reads",
    )
    _arrow(
        ax, (meta[0] - 0.6, y_ref + h_ref),
        (meta_bank[0] + 1.0, y_mem),
        color=DASHED_COLOR, style=(0, (4, 2)), lw=1.1, rad=0.15,
        label="rewrite",
    )

    # --- legend + title -------------------------------------------
    # Title + subtitle stacked tightly, then small gap before the
    # INFERENCE band begins.
    fig.suptitle(
        "Ratchet: a monotonic skill-library loop",
        y=0.96, fontsize=16, fontweight="bold",
    )
    fig.text(
        0.5, 0.92,
        "Every round grows an evidence-driven skill bank; a slower "
        "cadence rewrites the meta-skill that authors it.",
        ha="center", va="top",
        fontsize=12, fontstyle="italic", color="#333",
    )

    # Legend strip across the very bottom: solid vs dashed arrow
    # meanings + the three band colours.
    legend_y = 0.02
    ax.plot(
        [1.1, 1.6], [legend_y + 0.22, legend_y + 0.22],
        color=ARROW_COLOR, linewidth=1.5, solid_capstyle="round",
    )
    ax.text(
        1.7, legend_y + 0.22, "data flow",
        ha="left", va="center", fontsize=9, color="#222",
    )
    ax.plot(
        [3.5, 4.0], [legend_y + 0.22, legend_y + 0.22],
        color=DASHED_COLOR, linewidth=1.4,
        linestyle=(0, (4, 2)), solid_capstyle="round",
    )
    ax.text(
        4.1, legend_y + 0.22, "memory read / write",
        ha="left", va="center", fontsize=9, color="#222",
    )
    for i, (lbl, color) in enumerate([
        ("inference band", BAND_COLORS["inference"]),
        ("memory band",    BAND_COLORS["memory"]),
        ("reflection band", BAND_COLORS["reflection"]),
    ]):
        x = 6.7 + i * 2.3
        patch = FancyBboxPatch(
            (x, legend_y + 0.10),
            0.4, 0.28,
            boxstyle="round,pad=0.02,rounding_size=0.05",
            facecolor=color, edgecolor="#888", linewidth=0.8,
        )
        ax.add_patch(patch)
        ax.text(
            x + 0.5, legend_y + 0.22, lbl,
            ha="left", va="center", fontsize=9, color="#222",
        )

    # Reserve minimal top margin so the INFERENCE band sits right
    # under the subtitle; ~3% at bottom for the legend+chips strip.
    fig.tight_layout(rect=[0, 0.03, 1, 0.935])
    for target in (fig_path_png, fig_path_pdf):
        target.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(target, dpi=300, bbox_inches="tight")
        print(f"  wrote {target}")
    plt.close(fig)


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    out_dir = repo_root / "results" / "figures"
    draw(
        fig_path_png=out_dir / "pipeline_hero.png",
        fig_path_pdf=out_dir / "pipeline_hero.pdf",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
