"""Figure 5 --- corruption is a large movement, not a threshold flicker.

A ledger counts threshold crossings, so a fall from 0.60 to 0.40 and one from 0.99 to 0.01
are both one corruption. The obvious worry is that the counts are dominated by the former.
They are not, and the frozen control says by how much: across all 1,163 problems a model
that never trained never moved a solve rate by more than 0.234 over twenty independent
pairs, so any change beyond that
is outside the envelope of measurement noise entirely.

    python analysis/fig5_effects.py
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np

import json
from pathlib import Path

from audit import FLOORS, delta_pi, ledger
from style import AIME, FLOOR, INK, MATH, RULE, TEACH, save, use_style

ARMS = [("STaR", "star-hbl", MATH), ("maj.-vote SFT", "ttrl-hbl", AIME)]
# The measured frozen envelope is the column that matters, so it must be one of the ticks;
# the others bracket it. Its exact value comes from the cache, not from the three-decimal
# figure quoted in the text: solve rates are multiples of 1/128, one of which lands exactly
# on the envelope, so gating at the rounded 0.234 rather than at 0.234375 keeps three events
# a strict reading excludes and puts this panel one and two counts above Table 4.
OTHER_THRESHOLDS = [0.1, 0.35, 0.5]


def main() -> None:
    use_style()
    fig, (axl, axr) = plt.subplots(
        1, 2, figsize=(6.9, 2.05), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.28}
    )

    # ---- left: the frozen envelope, and where the events actually sit --------
    floor = np.abs(np.array(list(delta_pi(FLOORS["band"]).values())))
    # The envelope is the largest movement over *every* pair of independent base
    # evaluations, not the single pair this histogram happens to plot: a maximum grows
    # with the number of replicates, and quoting one pair understated it by 20% (F7).
    cache = Path(__file__).resolve().parent / "cache" / "nulls.json"
    envelope = json.loads(cache.read_text())["band"]["two_checkpoint"]["max_abs_delta"]["max"]

    bins = np.linspace(0, 0.9, 31)
    axl.hist(floor, bins=bins, color=FLOOR, alpha=0.85, lw=0,
             weights=np.full(floor.size, 1 / floor.size),
             label=f"frozen control, all $1{{,}}163$ problems")
    for name, run, colour in ARMS:
        learned, corrupted, pi, _, ckpts = ledger(run)
        t0, tT = ckpts[0], ckpts[-1]
        drops = np.array([pi[(t0, p)] - pi[(tT, p)] for p in corrupted])
        axl.hist(drops, bins=bins, histtype="step", lw=1.15, color=colour,
                 weights=np.full(drops.size, 1 / drops.size),
                 label=f"{name}, its {len(corrupted)} corruptions")
    axl.axvline(envelope, color=INK, lw=0.8, ls=(0, (3, 2)))
    axl.annotate(f"frozen envelope\n$|\\Delta\\hat\\pi|_{{\\max}} = {envelope:.3f}$",
                 xy=(envelope, 0.145), xytext=(0.285, 0.205), fontsize=7, color=INK,
                 va="center", linespacing=1.2,
                 arrowprops=dict(arrowstyle="-|>", lw=0.6, color=INK, shrinkA=1,
                                 shrinkB=2))
    axl.set_xlabel("magnitude of change in solve rate, $|\\Delta\\hat\\pi(p)|$")
    axl.set_ylabel("fraction of that series")
    axl.set_xlim(0, 0.9)
    axl.set_ylim(0, 0.46)
    axl.legend(loc="upper right", handlelength=1.3, borderpad=0.2, labelspacing=0.25)
    axl.set_title("Corruptions sit outside the noise envelope", loc="left", pad=4)

    # ---- right: survival of the counts under a practical-significance gate ---
    thresholds = sorted(OTHER_THRESHOLDS + [envelope])
    width = 0.36
    xs = np.arange(len(thresholds) + 1)
    for i, (name, run, colour) in enumerate(ARMS):
        learned, corrupted, pi, _, ckpts = ledger(run)
        t0, tT = ckpts[0], ckpts[-1]
        drops = np.array([pi[(t0, p)] - pi[(tT, p)] for p in corrupted])
        heights = [len(drops)] + [int((drops > t).sum()) for t in thresholds]
        axr.bar(xs + (i - 0.5) * width, heights, width=width, color=colour, alpha=0.88,
                lw=0, label=name)
        for x, h in zip(xs, heights):
            axr.text(x + (i - 0.5) * width, h + 2.5, str(h), ha="center", fontsize=7,
                     color=colour)

    axr.axvspan(1.5, 4.5, color=TEACH, alpha=0.06, lw=0, zorder=0)
    axr.text(3.0, 128, "beyond the frozen envelope", fontsize=7, color=TEACH,
             ha="center")
    axr.set_xticks(xs)
    # gates are labelled to three decimals, as the text quotes them
    axr.set_xticklabels(["any"] + [f"$>{round(t, 3):g}$" for t in thresholds])
    axr.set_xlabel("corruption events retained at a minimum drop")
    axr.set_ylabel("corruption events")
    axr.set_ylim(0, 172)
    axr.legend(loc="upper right", handlelength=1.2, borderpad=0.2)
    axr.axhline(0, color=RULE, lw=0.5)
    axr.set_title("Most survive a practical-significance gate", loc="left", pad=4)

    save(fig, "fig5_effects")


if __name__ == "__main__":
    main()
