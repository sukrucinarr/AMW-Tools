"""Figure 4 --- two ways an audit inverts its own headline.

Left: the noise floor under two definitions of "correct", across all three evaluation
sets. A single greedy sample manufactures transitions on a model that never trained; the
solve-rate estimator with a hysteresis band does not. On the largest benchmark the gap is
0.8% against 18.9% of problems.

Right: truncation rate per checkpoint. The distillation student adopted its teacher's
verbose style and began hitting the token cap, losing the final answer and registering as
capability loss. The self-evolution arms are flat, which is why their counts survive.

    python analysis/fig4_measurement.py
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np

from audit import floor_counts, truncation_by_checkpoint
from style import AIME, BAND, INK, MATH, RULE, TEACH, save, use_style

FLOORS = [
    ("MATH-500\n$n=200$", "noop-tinker-Qwen3-8B-n200k128", MATH),
    ("AIME\n$n=60$", "noop-tinker-aime-Qwen3-8B-n60k128", AIME),
    ("Band\n$n=1{,}163$", "noop-tinker-hardband-l-Qwen3-8B-n1163k128", BAND),
]

ARMS = [("STaR", "star-hbl", MATH), ("maj.-vote SFT", "ttrl-hbl", AIME),
        ("distillation", "distill-hbl", TEACH)]


def main() -> None:
    use_style()
    fig, (axl, axr) = plt.subplots(
        1, 2, figsize=(6.9, 2.4), gridspec_kw={"width_ratios": [1.15, 1], "wspace": 0.30}
    )

    # ---- left: spurious transitions under two definitions of "correct" -------
    x = np.arange(len(FLOORS))
    width = 0.34
    est, greedy = [], []
    for _, run, _ in FLOORS:
        el, ec = floor_counts(run, mode="sampled")
        gl, gc = floor_counts(run, mode="greedy")
        est.append(el + ec)
        greedy.append(gl + gc)
    sizes = [200, 60, 1163]
    est_pct = [100 * v / n for v, n in zip(est, sizes)]
    greedy_pct = [100 * v / n for v, n in zip(greedy, sizes)]

    axl.bar(x - width / 2, est_pct, width * 0.9, color=INK, alpha=0.80, linewidth=0,
            label="solve-rate estimator")
    axl.bar(x + width / 2, greedy_pct, width * 0.9, color="#C46A55", alpha=0.90,
            linewidth=0, label="single greedy sample")
    for xi, (e, g) in enumerate(zip(est_pct, greedy_pct)):
        axl.text(xi - width / 2, e + 0.45, f"{e:.1f}%", ha="center", fontsize=7.2,
                 color=INK)
        axl.text(xi + width / 2, g + 0.45, f"{g:.1f}%", ha="center", fontsize=7.2,
                 color="#C46A55")

    axl.set_xticks(x)
    axl.set_xticklabels([l for l, _, _ in FLOORS])
    axl.set_ylabel("problems changing state (%)")
    axl.set_ylim(0, 24)
    axl.legend(loc="upper left", handlelength=1.1, borderpad=0.2, labelspacing=0.3)

    # ---- right: truncation drift ---------------------------------------------
    for name, run, colour in ARMS:
        series = truncation_by_checkpoint(run)
        ts = sorted(series)
        axr.plot(ts, [100 * series[t] for t in ts], "o-", color=colour, markersize=4.2,
                 linewidth=1.2, markeredgecolor="white", markeredgewidth=0.5, label=name)

    axr.axhspan(0, 20, color=RULE, alpha=0.16, linewidth=0)
    axr.text(-0.05, 8.5, "stable", ha="left", fontsize=7.2, color="#6E6E6E")
    axr.set_xticks([0, 1, 2, 3])
    axr.set_xlabel("checkpoint $t$")
    axr.set_ylabel("completions hitting the token cap (%)")
    axr.set_ylim(0, 72)
    axr.legend(loc="upper right", handlelength=1.3, borderpad=0.2, labelspacing=0.3)

    save(fig, "fig4_measurement")


if __name__ == "__main__":
    main()
