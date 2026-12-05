"""Figure A5 --- where problems actually move, as a migration matrix.

The scatter in Figure 8 shows the same data, but a reader cannot count from it. Binning the
solve rate into five bands and tabulating the joint distribution of (before, after) makes
the bidirectionality legible: the mass below the diagonal is the corruption, and it is not
small for any arm.

    python analysis/figA5_migration.py
"""

from __future__ import annotations

import collections

import matplotlib.pyplot as plt
import numpy as np

from audit import solve_rates
from style import INK, save, use_style

ARMS = [("STaR", "star-hbl"), ("maj.-vote SFT", "ttrl-hbl"), ("distillation", "distill-hbl")]
EDGES = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0001]
TICKS = ["0–.2", ".2–.4", ".4–.6", ".6–.8", ".8–1"]


def migration(run: str) -> np.ndarray:
    problems, checkpoints, pi = solve_rates(run)
    t0, tT = checkpoints[0], checkpoints[-1]

    def band(v):
        for i in range(len(EDGES) - 1):
            if EDGES[i] <= v < EDGES[i + 1]:
                return i
        return len(EDGES) - 2

    m = np.zeros((5, 5), dtype=int)
    for p in problems:
        m[band(pi[(t0, p)]), band(pi[(tT, p)])] += 1
    return m


def main() -> None:
    use_style()
    fig, axes = plt.subplots(1, 3, figsize=(6.9, 2.30), gridspec_kw={"wspace": 0.22})

    mats = [migration(run) for _, run in ARMS]
    vmax = max(m.max() for m in mats)

    for ax, (name, _), m in zip(axes, ARMS, mats):
        ax.imshow(m, cmap="Purples", vmin=0, vmax=vmax, origin="lower", aspect="equal")
        for i in range(5):
            for j in range(5):
                ax.text(j, i, str(m[i, j]), ha="center", va="center", fontsize=6.4,
                        color="white" if m[i, j] > 0.55 * vmax else INK)
        # beneath the cell counts, so the rule never cuts through a digit
        ax.plot([-0.5, 4.5], [-0.5, 4.5], color=INK, lw=0.7, ls=(0, (3, 2)),
                alpha=0.55, zorder=0)
        below = int(np.tril(m, -1).sum())
        above = int(np.triu(m, 1).sum())
        ax.set_title(f"{name}: {above} up, {below} down", loc="left", pad=4, fontsize=8.5)
        ax.set_xticks(range(5))
        ax.set_xticklabels(TICKS, fontsize=6.6)
        ax.set_yticks(range(5))
        ax.set_yticklabels(TICKS if ax is axes[0] else [""] * 5, fontsize=6.6)
        ax.set_xlabel("$\\hat\\pi_3(p)$", labelpad=1)
        ax.set_xlim(-0.5, 4.5)
        ax.set_ylim(-0.5, 4.5)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0)

    axes[0].set_ylabel("$\\hat\\pi_0(p)$")
    save(fig, "figA5_migration")


if __name__ == "__main__":
    main()
