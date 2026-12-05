"""Figure A3 --- an evaluation set fixes which question it can answer.

Measured distribution of the untrained backbone's per-problem solve rate at k=128, one
panel per evaluation set, from the frozen-control records. Corruption events can only be
contributed by problems the model already solves; expansion events only by problems it
never solves in k samples. The populations are disjoint, so a set that is rich in one is
poor in the other.

    python analysis/figA3_populations.py
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np

from audit import FLOORS, solve_rates
from style import AIME, BAND, INK, MATH, RULE, save, use_style

PANELS = [
    ("AIME 2025/2026", FLOORS["aime"], AIME),
    ("difficulty band", FLOORS["band"], BAND),
    ("MATH-500", FLOORS["math500"], MATH),
]


def main() -> None:
    use_style()
    fig, axes = plt.subplots(1, 3, figsize=(6.9, 1.72), sharey=False,
                             gridspec_kw={"wspace": 0.30})

    for ax, (name, run, colour) in zip(axes, PANELS):
        problems, checkpoints, pi = solve_rates(run)
        v = np.array([pi[(checkpoints[0], p)] for p in problems])
        bins = np.linspace(0, 1, 21)
        heights, _, _ = ax.hist(v, bins=bins, color=colour, alpha=0.80, lw=0,
                                weights=np.full(v.size, 1 / v.size))
        ax.set_ylim(0, max(heights) * 1.42)
        ax.axvspan(0.41, 0.59, color="black", alpha=0.06, lw=0, zorder=0)

        unreached = int((v == 0).sum())
        solved = int((v >= 0.5).sum())
        ax.set_title(f"{name}  ($n$ = {len(problems):,})", loc="left", pad=3,
                     fontsize=8.5)
        ax.text(0.02, 0.96, f"{unreached} expandable", transform=ax.transAxes,
                fontsize=7, color=AIME, va="top")
        ax.text(0.98, 0.96, f"{solved} corruptible", transform=ax.transAxes,
                fontsize=7, color=MATH, va="top", ha="right")
        ax.set_xlim(0, 1)
        ax.set_xticks([0, 0.5, 1])
        ax.set_xlabel("$\\hat\\pi_0(p)$", labelpad=1)
        ax.axhline(0, color=RULE, lw=0.5)

    axes[0].set_ylabel("fraction of set")
    save(fig, "figA3_populations")


if __name__ == "__main__":
    main()
