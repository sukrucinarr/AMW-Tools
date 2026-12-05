"""Figure 3 --- transitions against the noise floor, and the seed variance behind them.

Left: learned and corrupted counts for the two self-evolution arms on the 1,163-problem
band, with bootstrap intervals over problems, and the frozen-model floor drawn as a band.
The floor is what makes the counts interpretable; without it a reader cannot tell 106
corruptions from 5.

Right: the same methods across three training seeds. The single-seed comparison on the
left is inside the majority-vote arm's own spread, which is the point of the panel.

    python analysis/fig3_transitions.py
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np

import json
from pathlib import Path

from audit import bootstrap
from style import AIME, FLOOR, INK, MATH, RULE, save, use_style

CACHE = Path(__file__).resolve().parent / "cache"

# CLR by training seed, 175-problem matched subsample (seed 0 shown at its own scale).
# CLR by seed on the *matched* 175-problem subsample, so that the panel shows a seed
# effect rather than a seed effect confounded with evaluation set (Table 5).
_ROB = json.loads((CACHE / "robustness.json").read_text())["seed_comparison_matched"]
SEEDS = {"STaR": [r["clr_matched"] for r in _ROB["STaR"]],
         "maj.-vote SFT": [r["clr_matched"] for r in _ROB["majority-vote SFT"]]}
SEED_COLOUR = {"STaR": MATH, "maj.-vote SFT": AIME}


def main() -> None:
    use_style()
    fig, (axl, axr) = plt.subplots(
        1, 2, figsize=(6.9, 2.5), gridspec_kw={"width_ratios": [1.5, 1], "wspace": 0.30}
    )

    # ---- left: counts against the floor --------------------------------------
    # The design-matched floor: the control given as many checkpoints as the arms have,
    # median over every ordering of the band's five independent base evaluations. The
    # two-checkpoint floor it replaces was roughly half as large (Section 4, F7).
    matched = json.loads((CACHE / "nulls.json").read_text())["band"]["four_checkpoint_matched"]
    fl, fc = matched["learned"]["median"], matched["corrupted"]["median"]
    arms = [("STaR", "star-hbl", MATH), ("maj.-vote SFT", "ttrl-hbl", AIME)]
    x = np.arange(2)
    width = 0.34

    for j, (name, run, colour) in enumerate(arms):
        b = bootstrap(run)
        for i, (label, iv) in enumerate((("learned", b.learned), ("corrupted", b.corrupted))):
            pos = i + (j - 0.5) * width
            axl.bar(pos, iv.point, width=width * 0.86, color=colour,
                    alpha=0.30 if i else 0.85, linewidth=0)
            axl.plot([pos, pos], [iv.lo, iv.hi], color=colour, linewidth=1.0)
            axl.text(pos, iv.hi + 5, f"{int(iv.point)}", ha="center", fontsize=7.5,
                     color=colour)

    axl.axhspan(0, max(fl, fc), color=FLOOR, alpha=0.55, linewidth=0, zorder=0)
    axl.text(1.46, max(fl, fc) + 3, "design-matched floor", ha="right", fontsize=7.5,
             color="#6E6E6E")
    axl.set_xticks(x)
    axl.set_xticklabels(["learned", "corrupted"])
    axl.set_ylabel("problems (of 1,163)")
    axl.set_title("Counts against the frozen-model floor", loc="left", pad=4)
    axl.set_ylim(0, 200)

    handles = [plt.Rectangle((0, 0), 1, 1, color=c, alpha=0.85) for _, _, c in arms]
    axl.legend(handles, [n for n, _, _ in arms], loc="upper right", handlelength=1.1,
               borderpad=0.2, labelspacing=0.3)

    # ---- right: seed spread ---------------------------------------------------
    for j, (name, values) in enumerate(SEEDS.items()):
        colour = SEED_COLOUR[name]
        jitter = np.linspace(-0.055, 0.055, len(values))
        axr.plot([j, j], [min(values), max(values)], color=colour, linewidth=1.0,
                 alpha=0.55, zorder=1)
        axr.plot(np.full(len(values), j) + jitter, values, "o", color=colour,
                 markersize=5.0, markeredgecolor="white", markeredgewidth=0.6, zorder=3)
        axr.plot([j - 0.14, j + 0.14], [np.mean(values)] * 2, color=colour,
                 linewidth=1.4, zorder=2)
        # SD sits above its own cluster; putting it beside the mean collided with the
        # threshold annotation on the right.
        axr.text(j, max(values) + 0.075, f"SD {np.std(values, ddof=1):.2f}",
                 fontsize=7.5, color=colour, ha="center", va="bottom")

    axr.axhline(1.0, color=RULE, linewidth=0.7, linestyle=(0, (3, 2)))
    # The seed cluster for the second method sits near x=1, so the annotation is anchored
    # to the right margin with a gap wide enough that no glyph touches an error bar.
    axr.text(2.02, 1.005, "$\\mathrm{CLR}=1$", ha="right", va="bottom", fontsize=7.2,
             color="#6E6E6E")
    axr.text(2.02, 0.960, "destroys $=$ creates", ha="right", va="top", fontsize=6.8,
             color="#8A8A8A")
    axr.set_xticks([0, 1])
    axr.set_xticklabels(list(SEEDS))
    axr.set_xlim(-0.45, 2.10)
    axr.set_ylim(0.25, 1.80)
    axr.set_ylabel("corruption-to-learning ratio")
    axr.set_title("The same comparison across three seeds", loc="left", pad=4)

    save(fig, "fig3_transitions")


if __name__ == "__main__":
    main()
