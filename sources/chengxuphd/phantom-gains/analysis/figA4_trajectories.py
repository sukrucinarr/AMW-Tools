"""Figure A4 --- what the endpoint comparison hides: the path taken to it.

Every headline number in this paper is a comparison between checkpoint 0 and checkpoint 3.
That is the right summary, but it conceals two things the per-checkpoint view shows plainly:
distillation peaks at round 1 and then declines under its own truncation drift, and the
majority-vote arm's accuracy peaks at round 2 while its corruption count keeps climbing.
Counts compare each checkpoint with checkpoint 0; they are a running state, not a total.

    python analysis/figA4_trajectories.py
"""

from __future__ import annotations

import math

import matplotlib.pyplot as plt

from audit import FLOORS, axes_of, cells
from style import AIME, FLOOR, INK, MATH, RULE, TEACH, save, use_style

ARMS = [("STaR", "star-hbl", MATH, "-", "o"),
        ("maj.-vote SFT", "ttrl-hbl", AIME, "-", "s"),
        ("distillation", "distill-hbl", TEACH, "--", "D")]


def per_checkpoint(run: str, z: float = 2.0, k: int = 128):
    d = cells(run)
    problems, checkpoints = axes_of(run)
    pi = {(t, p): d[(t, p)][1] / d[(t, p)][0]
          for t in checkpoints for p in problems if d.get((t, p)) and d[(t, p)][0]}
    hi, lo = 0.5 + z * math.sqrt(1 / (4 * k)), 0.5 - z * math.sqrt(1 / (4 * k))
    first = {p: ("S" if pi[(checkpoints[0], p)] >= 0.5 else "U") for p in problems}
    state = dict(first)
    acc, learned, corrupted = [], [], []
    for t in checkpoints:
        if t != checkpoints[0]:
            for p in problems:
                v = pi.get((t, p))
                if v is None:
                    continue
                state[p] = "S" if v >= hi else ("U" if v < lo else state[p])
        acc.append(sum(pi[(t, p)] for p in problems) / len(problems))
        learned.append(sum(1 for p in problems if first[p] == "U" and state[p] == "S"))
        corrupted.append(sum(1 for p in problems if first[p] == "S" and state[p] == "U"))
    return checkpoints, acc, learned, corrupted


def main() -> None:
    use_style()
    fig, axes = plt.subplots(1, 3, figsize=(6.9, 2.02), gridspec_kw={"wspace": 0.30})

    series = {}
    for name, run, colour, ls, marker in ARMS:
        series[name] = per_checkpoint(run)

    for ax, idx, ylabel, title in [
        (axes[0], 1, "mean accuracy", "Accuracy peaks at different rounds"),
        (axes[1], 2, "problems learned vs $t_0$", "Learning against the baseline"),
        (axes[2], 3, "problems corrupted vs $t_0$", "So does corruption"),
    ]:
        for name, run, colour, ls, marker in ARMS:
            ts = series[name][0]
            ax.plot(ts, series[name][idx], ls, marker=marker, ms=3.2, lw=1.2,
                    color=colour, label=name)
        ax.set_xticks([0, 1, 2, 3])
        ax.set_xlabel("checkpoint $t$", labelpad=1)
        ax.set_ylabel(ylabel)
        ax.set_title(title, loc="left", pad=4, fontsize=8.5)
        ax.axhline(0, color=RULE, lw=0.5)

    # the design-matched frozen floor: the control given as many checkpoints as the arms
    import json
    from pathlib import Path
    matched = json.loads((Path(__file__).resolve().parent / "cache" / "nulls.json")
                         .read_text())["band"]["four_checkpoint_matched"]
    fl, fc = matched["learned"]["median"], matched["corrupted"]["median"]
    axes[1].axhspan(0, fl, color=FLOOR, alpha=0.6, lw=0, zorder=0)
    axes[2].axhspan(0, fc, color=FLOOR, alpha=0.6, lw=0, zorder=0)
    axes[2].text(3.0, fc + 6, "floor", ha="right", fontsize=7, color="#6E6E6E")

    axes[0].legend(loc="lower right", handlelength=1.5, borderpad=0.2,
                   labelspacing=0.22)
    save(fig, "figA4_trajectories")


if __name__ == "__main__":
    main()
