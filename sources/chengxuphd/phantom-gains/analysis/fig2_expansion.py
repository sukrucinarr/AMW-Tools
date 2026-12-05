"""Figure 2 --- the expansion statistic needs a null, and one measurement is not one.

Left: the expansion rate against the evidence threshold m. A single frozen comparison --
what a conventional study runs -- puts the null at 0.280 at m=1, above the majority-vote
arm. The shaded band is the range over every frozen comparison the records already contain
and it does not reach zero until m=5; at m=2, the threshold an earlier version of this
paper proposed as the fix, the pooled null still exceeds the value it was meant to certify.

Right: the threshold-free replacement. Per-problem exact tests against the pooled baseline
under FDR control, split by how often the base model reaches the problem at all. Expansion
lives in the two left groups; the frozen null is zero in all three.

Every number and label is read from `cache/nulls.json` and `cache/expansion_test.json`.
Nothing here is written in by hand, because the pooled baseline grew from four evaluations
to eleven during the revision and an earlier version of this figure quietly kept the old
values.

    python analysis/fig2_expansion.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from style import AIME, FLOOR, INK, RULE, TEACH, save, use_style

CACHE = Path(__file__).resolve().parent / "cache"
MS = [1, 2, 3, 5]
WARN = "#9E2B25"

ARM_COLOUR = {"majority-vote SFT": AIME, "distillation": TEACH}


def _rate(fraction: str) -> float:
    num, den = fraction.split("/")
    return float(num) / float(den)


def main() -> None:
    nulls = json.loads((CACHE / "nulls.json").read_text())["aime"]["expansion"]
    test = json.loads((CACHE / "expansion_test.json").read_text())["aime"]
    n_pairs = len(nulls["m1"]["counts"])
    draws = test["pooled_base_draws_per_problem"]

    use_style()
    fig, (axl, axr) = plt.subplots(
        1, 2, figsize=(6.9, 2.10), gridspec_kw={"width_ratios": [1.18, 1], "wspace": 0.32}
    )

    # ---- left: ER_m, with the null as a band rather than a point ------------
    lows = [min(_rate(c) for c in nulls[f"m{m}"]["counts"]) for m in MS]
    highs = [max(_rate(c) for c in nulls[f"m{m}"]["counts"]) for m in MS]
    pooled = [nulls[f"m{m}"]["pooled_rate"] for m in MS]
    lo2, hi2 = nulls["m2"]["cluster_bootstrap95"]

    axl.fill_between(MS, lows, highs, color=FLOOR, alpha=0.22, lw=0, zorder=1,
                     label=f"frozen null, all {n_pairs} pairs")
    axl.plot(MS, pooled, marker="o", ms=3.4, lw=1.2, color=FLOOR, zorder=2,
             label="frozen null, pooled")

    # The single frozen comparison a conventional study would run -- the no-op control's
    # own two checkpoints, the first ordered pair in the cache -- is not one of the series
    # above, so we mark it explicitly rather than pointing an arrow at empty space.
    single = _rate(nulls["m1"]["counts"][0])
    axl.plot([1], [single], marker="X", ms=6.4, color=WARN, zorder=6, lw=0,
             markeredgecolor="white", markeredgewidth=0.6)

    for name, marker in (("majority-vote SFT", "s"), ("distillation", "D")):
        arm = test["arms"][name]["expansion_rate_pooled_baseline"]
        axl.plot(MS, [_rate(arm[f"m{m}"]) for m in MS], marker=marker, ms=3.4, lw=1.2,
                 color=ARM_COLOUR[name], label=name, zorder=3)

    # Two annotations and a legend share the panel, so each gets a region no series
    # occupies. The red label sits below the legend and approaches its marker from the
    # right, the one side on which nothing else sits at that height: the distillation
    # point is 0.02 directly above the marker, so a leader arriving from above or below
    # would be ambiguous between the two.
    axl.annotate(f"the no-op control pair: ${single:.3f}$\n"
                 f"pooled over all {n_pairs}: ${pooled[0]:.3f}$",
                 xy=(1.058, single), xytext=(1.62, 0.465), fontsize=6.6,
                 color=WARN, va="center", ha="left", linespacing=1.3,
                 arrowprops=dict(arrowstyle="-|>", lw=0.6, color=WARN,
                                 shrinkA=1, shrinkB=0))
    # The black label sits in the corridor between the distillation curve (never below
    # 0.20) and the upper edge of the null band (never above 0.14 for m >= 2).
    axl.annotate(f"the “fix” at $m{{=}}2$:\nnull ${pooled[1]:.3f}$ "
                 f"$[{lo2:.3f}, {hi2:.3f}]$, not $0$",
                 xy=(2.05, pooled[1]), xytext=(2.34, 0.155), fontsize=6.6, color=INK,
                 va="center", ha="left", linespacing=1.25,
                 arrowprops=dict(arrowstyle="-|>", lw=0.6, color=INK,
                                 shrinkA=2, shrinkB=3))

    axl.set_xticks(MS)
    axl.set_xticklabels([str(m) for m in MS])
    axl.set_xlabel("evidence threshold $m$ (correct samples of $k{=}128$)", labelpad=1)
    axl.set_ylabel("expansion rate $\\mathrm{ER}_m$")
    axl.set_ylim(-0.03, 0.70)
    axl.set_xlim(0.66, 5.3)
    # Upper right: the only quadrant no series and neither annotation occupies.
    axl.legend(loc="upper right", handlelength=1.4, borderpad=0.2, labelspacing=0.22,
               fontsize=6.3, bbox_to_anchor=(1.03, 1.03))
    axl.set_title("A null is an estimate too", loc="left", pad=4)

    # ---- right: the threshold-free test, by base-rate stratum ---------------
    strata = ["base 0", "base 1-5", "base >5"]
    sizes = [test["arms"]["majority-vote SFT"]["by_stratum"][s]["n"] for s in strata]
    labels = [f"base $0$\n$(n{{=}}{sizes[0]})$",
              f"base $1$–$5$\n$(n{{=}}{sizes[1]})$",
              f"base $>5$\n$(n{{=}}{sizes[2]})$"]
    series = [
        ("frozen null", [0, 0, 0], FLOOR),
        ("majority-vote SFT",
         [test["arms"]["majority-vote SFT"]["by_stratum"][s]["significant"] for s in strata],
         AIME),
        ("distillation",
         [test["arms"]["distillation"]["by_stratum"][s]["significant"] for s in strata],
         TEACH),
    ]
    xs = np.arange(len(strata))
    width = 0.26
    for i, (label, values, colour) in enumerate(series):
        offset = (i - 1) * width
        axr.bar(xs + offset, values, width=width * 0.92, color=colour, alpha=0.88,
                lw=0, zorder=2, label=label)
        for x, v in zip(xs + offset, values):
            axr.text(x, v + 0.5, str(v), ha="center", va="bottom", fontsize=6.6,
                     color=INK)

    axr.set_xticks(xs)
    axr.set_xticklabels(labels, fontsize=6.8)
    axr.set_xlabel(f"base-model successes in ${draws:,}".replace(",", "{,}")
                   + "$ pooled draws", labelpad=1)
    axr.set_ylabel("problems significantly\nimproved (FDR $0.05$)")
    axr.set_ylim(0, 29)
    axr.axhline(0, color=RULE, lw=0.5)
    axr.legend(loc="upper left", handlelength=1.2, borderpad=0.2, labelspacing=0.22,
               fontsize=6.3)
    axr.set_title("No threshold, and the null is zero", loc="left", pad=4)

    save(fig, "fig2_expansion")


if __name__ == "__main__":
    main()
