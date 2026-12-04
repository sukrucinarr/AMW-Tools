# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Analyse + plot the output of ``scripts/run_skill_loop.py``.

Reads ``<run_dir>/loop.json`` and writes, next to it:
  * ``loop_curve.png`` — three-panel figure with the learning curve,
    bank composition, and synthesis activity.
  * ``loop_summary.md`` — markdown table + prose summary.

Matplotlib is an optional dependency; the markdown summary is always
written so this stays useful on a headless CI without matplotlib.

The learning curve is the primary signal the loop produces, so it's
the top panel, rendered with:
  * eval pass@1 per round (bold),
  * best-so-far running max as a dashed reference (where training is
    actually converging vs. bouncing),
  * round-0 baseline as a horizontal line (delta-over-baseline),
  * train pass@1 as a secondary light line,
  * rolled-back rounds marked with a red X so regressions are visible.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _fmt(x: float) -> str:
    return f"{x:.3f}"


def _running_max(values: list[float]) -> list[float]:
    best: list[float] = []
    cur = float("-inf")
    for v in values:
        cur = max(cur, v)
        best.append(cur)
    return best


def _write_markdown(report: dict, out_path: Path) -> None:
    rounds = report.get("rounds", [])
    suite = report.get("suite", "?")
    lines = [
        f"# Skill-loop results — {suite}",
        "",
        f"Rounds: **{len(rounds)}**  "
        + ("(early-stopped)" if report.get("early_stopped") else ""),
        "",
        "| round | eval pass@1 | baseline | Δ | train pass@1 | synth skills | synth meta | ACTIVE | DEPREC | rolled back | wall (s) |",
        "| ----- | ----------- | -------- | - | ------------ | ------------ | ---------- | ------ | ------ | ----------- | -------- |",
    ]
    for r in rounds:
        fb = r.get("eval_baseline_pass_at_1")
        delta = r.get("eval_delta_over_baseline")
        delta_cell = (
            f"{'+' if delta >= 0 else ''}{_fmt(delta)}"
            if delta is not None
            else "—"
        )
        lines.append(
            f"| {r['round_idx']} "
            f"| {_fmt(r['eval_pass_at_1'])} "
            f"| {_fmt(fb) if fb is not None else '—'} "
            f"| {delta_cell} "
            f"| {_fmt(r['train_pass_at_1'])} "
            f"| {len(r['skills_synthesised'])} "
            f"| {len(r['metaskills_synthesised'])} "
            f"| {r['bank_active_after_curate']} "
            f"| {r.get('bank_deprecated_after_curate', 0)} "
            f"| {'✗' if r.get('rolled_back') else ''} "
            f"| {r['wall_time_s']:.1f} |"
        )

    if len(rounds) >= 2:
        evals = [r["eval_pass_at_1"] for r in rounds]
        first = evals[0]
        last = evals[-1]
        best = max(evals)
        best_idx = evals.index(best)
        delta = last - first
        best_delta = best - first
        lines += [
            "",
            "## Learning curve",
            "",
            f"- round 0 eval pass@1: **{_fmt(first)}**",
            f"- round {rounds[-1]['round_idx']} eval pass@1: **{_fmt(last)}** "
            f"({'+' if delta >= 0 else ''}{_fmt(delta)} vs round 0)",
            f"- best-seen: **{_fmt(best)}** at round {best_idx} "
            f"({'+' if best_delta >= 0 else ''}{_fmt(best_delta)} vs round 0)",
        ]
        if any(r.get("rolled_back") for r in rounds):
            rolled = [r["round_idx"] for r in rounds if r.get("rolled_back")]
            lines.append(f"- rolled-back rounds: {rolled}")
        if report.get("early_stop_reason"):
            lines.append(f"- early-stop reason: {report['early_stop_reason']}")

    out_path.write_text("\n".join(lines) + "\n")


def _write_plot(report: dict, out_path: Path) -> bool:
    try:
        import matplotlib.pyplot as plt  # type: ignore
    except ImportError:
        print("matplotlib not installed; skipping plot", file=sys.stderr)
        return False

    rounds = report.get("rounds", [])
    if not rounds:
        return False

    xs = [r["round_idx"] for r in rounds]
    eval_y = [r["eval_pass_at_1"] for r in rounds]
    train_y = [r["train_pass_at_1"] for r in rounds]
    best_y = _running_max(eval_y)
    baseline = eval_y[0]

    active = [r["bank_active_after_curate"] for r in rounds]
    deprecated = [r.get("bank_deprecated_after_curate", 0) for r in rounds]

    synth_counts = [len(r["skills_synthesised"]) for r in rounds]
    meta_rounds = [
        r["round_idx"] for r in rounds if r["metaskills_synthesised"]
    ]
    rolled_back_xs = [r["round_idx"] for r in rounds if r.get("rolled_back")]
    rolled_back_ys = [
        r["eval_pass_at_1"] for r in rounds if r.get("rolled_back")
    ]

    suite = report.get("suite", "?")
    fig, (ax_curve, ax_bank, ax_synth) = plt.subplots(
        3, 1, figsize=(9, 9), sharex=True, gridspec_kw={"height_ratios": [3, 2, 1.5]}
    )

    # --- Panel 1: learning curve ---
    ax_curve.plot(
        xs, eval_y, "o-", color="tab:blue", linewidth=2.2, label="eval pass@1"
    )
    ax_curve.plot(
        xs,
        best_y,
        "--",
        color="tab:blue",
        alpha=0.5,
        linewidth=1.3,
        label="best-so-far",
    )
    ax_curve.plot(
        xs,
        train_y,
        "o-",
        color="tab:orange",
        alpha=0.55,
        linewidth=1.2,
        label="train pass@1",
    )
    ax_curve.axhline(
        baseline,
        color="gray",
        linestyle=":",
        linewidth=1.0,
        label=f"round-0 baseline = {baseline:.3f}",
    )
    if rolled_back_xs:
        ax_curve.scatter(
            rolled_back_xs,
            rolled_back_ys,
            marker="x",
            color="tab:red",
            s=90,
            zorder=5,
            label="rolled back",
        )
    ax_curve.set_ylabel("pass@1")
    ax_curve.set_ylim(0, 1)
    ax_curve.grid(True, alpha=0.3)
    ax_curve.legend(loc="best", fontsize=9)
    best_last = best_y[-1]
    delta = eval_y[-1] - baseline
    ax_curve.set_title(
        f"Ratchet loop | {suite}   |   "
        f"round 0: {baseline:.3f}   "
        f"last: {eval_y[-1]:.3f} ({'+' if delta >= 0 else ''}{delta:.3f})   "
        f"best: {best_last:.3f}",
        fontsize=11,
    )

    # --- Panel 2: bank composition stacked ---
    ax_bank.bar(xs, active, color="tab:green", label="ACTIVE")
    ax_bank.bar(
        xs,
        deprecated,
        bottom=active,
        color="tab:gray",
        alpha=0.45,
        label="DEPRECATED",
    )
    ax_bank.set_ylabel("skills in bank")
    ax_bank.grid(True, axis="y", alpha=0.3)
    ax_bank.legend(loc="best", fontsize=9)

    # --- Panel 3: synthesis activity ---
    ax_synth.bar(xs, synth_counts, color="tab:purple", alpha=0.8)
    for mr in meta_rounds:
        ax_synth.axvline(
            mr, color="tab:purple", linestyle="--", linewidth=1.2, alpha=0.6
        )
        ax_synth.text(
            mr,
            ax_synth.get_ylim()[1] if ax_synth.get_ylim()[1] > 0 else 0.5,
            "  meta",
            color="tab:purple",
            fontsize=8,
            va="top",
            ha="left",
        )
    ax_synth.set_ylabel("new skills / round")
    ax_synth.set_xlabel("round")
    ax_synth.grid(True, axis="y", alpha=0.3)
    # Force integer ticks on round axis
    ax_synth.set_xticks(xs)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="plot_skill_loop")
    p.add_argument("loop_json", type=Path)
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="defaults to loop_json's directory",
    )
    args = p.parse_args(argv)

    report = json.loads(args.loop_json.read_text())
    out_dir = args.out_dir or args.loop_json.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "loop_summary.md"
    _write_markdown(report, md_path)
    print(f"wrote {md_path}")

    png_path = out_dir / "loop_curve.png"
    if _write_plot(report, png_path):
        print(f"wrote {png_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
