"""Figure A1 --- where probability mass moves, problem by problem.

Each point is one evaluation problem: its solve rate under the base model against its
solve rate after evolution. This is the consolidation claim in its rawest form. Points
climb above the diagonal, so the methods do help --- but the left edge stays empty.
Problems the base model never solves (x = 0) are the only ones whose movement would
constitute new capability, and almost none of them move.

The distillation panel is the contrast: its left edge is populated.

    python analysis/figA1_shift.py
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np

from audit import solve_rates
from style import AIME, INK, MATH, RULE, TEACH, save, use_style

K = 128  # samples per problem per checkpoint; the m >= 2 gate is counted against it

PANELS = [
    ("STaR",           "star-hbl",      3, "difficulty band", MATH),
    ("maj.-vote SFT",  "ttrl-hbl",      3, "difficulty band", AIME),
    ("maj.-vote SFT",  "mvsft-aime-s0", 3, "AIME",            AIME),
    ("distillation",   "distill-aime",  3, "AIME",            TEACH),
]


def main() -> None:
    use_style()
    fig, axes = plt.subplots(1, 4, figsize=(6.9, 1.98),
                             gridspec_kw={"wspace": 0.16})

    for ax, (name, run, last_t, bench, colour) in zip(axes, PANELS):
        base = solve_rates(run, 0)
        final = solve_rates(run, last_t)
        shared = sorted(set(base) & set(final))
        x = np.array([base[p] for p in shared])
        y = np.array([final[p] for p in shared])

        ax.plot([0, 1], [0, 1], color=RULE, linewidth=0.6, linestyle=(0, (3, 2)),
                zorder=1)
        # the band edge below which a problem could only ever have been "expanded"
        ax.axvspan(-0.035, 0.012, color=colour, alpha=0.10, linewidth=0, zorder=0)

        jitter = (np.random.default_rng(0).random(len(x)) - 0.5) * 0.012
        ax.scatter(x + jitter, y + jitter, s=4.2, color=colour, alpha=0.32,
                   linewidths=0, zorder=2)

        # m >= 2, matching the main text. A single correct sample in 128 is what the
        # frozen control produces, so labelling those "expanded" here while the rest of
        # the paper argues they are noise would contradict the paper's own thesis.
        expanded = int(((x == 0) & (y * K >= 2)).sum())
        candidates = int((x == 0).sum())
        ax.text(0.045, 0.985, f"{name}\n{bench}", transform=ax.transAxes,
                fontsize=8, va="top", color=INK, linespacing=1.25)
        ax.text(0.955, 0.045,
                f"{expanded}/{candidates}\nexpanded" if candidates else "no\ncandidates",
                transform=ax.transAxes, fontsize=7.2, ha="right", va="bottom",
                color=colour, linespacing=1.25)

        ax.set_xlim(-0.045, 1.03)
        # headroom so the panel label sits above the cloud rather than on it
        ax.set_ylim(-0.045, 1.20)
        ax.set_xticks([0, 0.5, 1])
        ax.set_yticks([0, 0.5, 1])
        ax.set_aspect("equal")
        ax.set_xlabel("$\\hat{\\pi}_0(p)$")

    axes[0].set_ylabel("$\\hat{\\pi}_T(p)$")
    for ax in axes[1:]:
        ax.set_yticklabels([])

    save(fig, "figA1_shift")


if __name__ == "__main__":
    main()
