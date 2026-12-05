"""Figure A2 --- the difficulty band, and why selecting on solve rate cannot bias it.

Left: the pool of 10,999 held-out training problems from which the band is drawn, and the
1,163 retained. Selection keeps the ambiguous middle, where both the corruptible and the
learnable populations are large at once.

Right: the selection estimate (k=8) against the fresh re-measurement at k=128 used as
checkpoint 0. Regression to the mean is visible --- the retained band widens on
re-measurement --- and this is exactly why the two measurements must be independent. The
ledger's baseline is the k=128 column, never the k=8 one used to choose.

    python analysis/figA2_band.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from audit import solve_rates
from style import BAND, INK, REPO, RULE, save, use_style

SUBSET = REPO / "data" / "subsets" / "hardband_large.json"
PROFILE = "hardband-profile-Qwen3-8B-n11000k8"
FLOOR = "noop-tinker-hardband-l-Qwen3-8B-n1163k128"
LO, HI = 0.25, 0.75


def main() -> None:
    use_style()
    fig, (axl, axr) = plt.subplots(1, 2, figsize=(6.9, 2.35),
                                   gridspec_kw={"wspace": 0.28})

    pool = solve_rates(PROFILE, 0)
    payload = json.loads(SUBSET.read_text(encoding="utf-8"))
    selected = {r["problem_id"]: r["selection_solve_rate"] for r in payload["problems"]}

    # ---- left: pool vs retained ----------------------------------------------
    bins = np.linspace(0, 1, 21)
    axl.hist(list(pool.values()), bins=bins, color=RULE, alpha=0.40, linewidth=0,
             label=f"pool ($n$={len(pool):,})")
    axl.hist(list(selected.values()), bins=bins, color=BAND, alpha=0.85, linewidth=0,
             label=f"retained ($n$={len(selected):,})")
    axl.axvline(LO, color=INK, linewidth=0.6, linestyle=(0, (3, 2)))
    axl.axvline(HI, color=INK, linewidth=0.6, linestyle=(0, (3, 2)))
    axl.set_title("Pool and retained band", loc="left", pad=4)
    axl.set_xlabel("selection solve rate at $k=8$")
    axl.set_ylabel("problems")
    axl.set_xlim(0, 1)
    axl.legend(loc="upper left", handlelength=1.0, borderpad=0.2, labelspacing=0.3)

    # ---- right: selection estimate vs independent re-measurement --------------
    remeasured = solve_rates(FLOOR, 0)
    shared = sorted(set(selected) & set(remeasured))
    x = np.array([selected[p] for p in shared])
    y = np.array([remeasured[p] for p in shared])

    axr.plot([0, 1], [0, 1], color=RULE, linewidth=0.6, linestyle=(0, (3, 2)))
    axr.axhspan(0.4116, 0.5884, color="black", alpha=0.055, linewidth=0)
    jitter = (np.random.default_rng(1).random(len(x)) - 0.5) * 0.02
    axr.scatter(x + jitter, y, s=4.0, color=BAND, alpha=0.30, linewidths=0)
    axr.set_title("Regression to the mean, and why it is harmless", loc="left", pad=4)
    axr.set_xlabel("selection estimate, $k=8$")
    axr.set_ylabel("re-measured at $k=128$ (checkpoint 0)")
    axr.set_xlim(0.18, 0.82)
    axr.set_ylim(-0.03, 1.03)
    axr.text(0.795, 0.50, "hysteresis\nband", ha="right", va="center", fontsize=7.0,
             color="#6E6E6E", linespacing=1.2)
    axr.text(0.205, 0.965, f"$r={np.corrcoef(x, y)[0,1]:.2f}$", fontsize=7.5,
             color=INK, va="top")

    save(fig, "figA2_band")


if __name__ == "__main__":
    main()
