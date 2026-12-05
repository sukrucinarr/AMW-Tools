#!/usr/bin/env python3
"""Regenerate Figure 4 -- iterative refinement with PQSG (Wan 2.2 TI2V-5B, 50 videos).

PQSG line uses the standard expanded-edge method; VideoPhy2-AutoEval baseline is
edge-independent. Per-iteration PQSG scores are read from data/refinement_per_iter.csv
(falling back to the locked values below). Saves a PDF + PNG to results/.
"""

import csv
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt

mpl.rcParams.update({"font.family": "serif", "font.size": 17, "axes.linewidth": 1.2,
                     "xtick.major.width": 1.2, "ytick.major.width": 1.2,
                     "xtick.labelsize": 16, "ytick.labelsize": 16,
                     "pdf.fonttype": 42, "ps.fonttype": 42})

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "refinement_per_iter.csv"
OUT = ROOT / "results" / "figure4_refinement"

ITERS = [0, 1, 2, 3, 4]
PQSG_LOCKED = [59.07, 74.19, 81.94, 80.79, 80.73]      # expanded-edge PQSG, %
VIDEOPHY2 = [64.0, 65.2, 67.2, 67.6, 68.8]              # VideoPhy2-AutoEval baseline, %


def load_pqsg():
    """Average the per-video 'improved' (expanded-edge) score per iteration -> percent."""
    if not CSV.exists():
        return PQSG_LOCKED
    try:
        acc = {}
        for r in csv.DictReader(open(CSV)):
            it = int(r["iter"])
            acc.setdefault(it, []).append(float(r["improved"]))
        return [round(100 * sum(acc[i]) / len(acc[i]), 2) for i in ITERS]
    except Exception:
        return PQSG_LOCKED


def main():
    pqsg = load_pqsg()
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    ax.plot(ITERS, pqsg, color="#5B8BD0", marker="o", markersize=13,
            markerfacecolor="#5B8BD0", markeredgecolor="white", markeredgewidth=1.0,
            linewidth=3.2, label="PQSG")
    ax.plot(ITERS, VIDEOPHY2, color="#7ECAC2", marker="^", markersize=12,
            markerfacecolor="#7ECAC2", markeredgecolor="white", markeredgewidth=1.0,
            linewidth=3.2, label="VideoPhy-2-AutoEval")
    ax.set_xlabel("Iteration", fontsize=18)
    ax.set_ylabel("Score (%)", fontsize=18)
    ax.set_xticks(ITERS)
    allv = pqsg + VIDEOPHY2
    ax.set_ylim(max(0, min(allv) - 5), min(100, max(allv) + 5))
    ax.legend(loc="lower right", frameon=False, fontsize=15)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    plt.tight_layout()
    fig.savefig(OUT.with_suffix(".pdf"), bbox_inches="tight", dpi=300)
    fig.savefig(OUT.with_suffix(".png"), bbox_inches="tight", dpi=300)
    plt.close(fig)
    print(f"Saved {OUT}.pdf / .png")
    print("Iter  PQSG   VideoPhy2")
    for i in ITERS:
        print(f"{i:<5} {pqsg[i]:>5.1f}% {VIDEOPHY2[i]:>5.1f}%")


if __name__ == "__main__":
    main()
