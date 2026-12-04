# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Render the main learning-curve figure for the paper.

Overlays three condition-families — v6 full system, A1 NO-SKILLS
null, A2 RETRIEVAL-ONLY (and whichever later ablations have
completed) — each averaged across its 3 seeds with a shaded ±std
envelope so reviewers can see both signal and seed variance at a
glance.

Reads loop.json from each run_dir; writes
``results/figures/learning_curves.{png,pdf}``.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.rcParams['pdf.fonttype'] = 42
matplotlib.rcParams['ps.fonttype'] = 42
matplotlib.rcParams['text.usetex'] = True
matplotlib.rcParams['font.family'] = 'serif'
matplotlib.rcParams['font.serif'] = ['Computer Modern Roman']
import matplotlib.pyplot as plt
import numpy as np


REPO_ROOT = Path(__file__).resolve().parents[1]
MBPP = REPO_ROOT / "results" / "mbpp"
OUT_DIR = REPO_ROOT / "results" / "figures"


# Each entry: (display name, colour, glob-pattern).
# Glob matches the run_dir suffix that identifies the condition +
# includes all 3 seeds.
CONDITIONS = [
    ("Default", "#2C7FB8", "*_v6_s*"),
    ("A1 no skill injection", "#555555", "*_a1_no_skills_s*"),
    ("A2 retrieval-only routing", "#C49A2C", "*_a2_retrieval_only_s*"),
    ("A3 no meta-skill", "#3E8E55", "*_a3_no_meta_s*"),
    ("A4 harsh retirement", "#A855F7", "*_a4_harsh_retire_s*"),
    ("A5 no canonicalisation", "#E91E63", "*_a5_no_canon_s*"),
    ("A6 no cover-guard", "#FF7043", "*_a6_no_guard_s*"),
    ("A7 bank cap=100", "#607D8B", "*_a7_bank100_s*"),
    ("A8 meta-synth refresh", "#00BCD4", "*_a8_metasynth_s*"),
]


def _load_curves(pattern: str) -> list[list[float]]:
    """Return the eval pass@1 curve for every completed run matching
    ``pattern``. A run counts as 'completed' once its ``loop.json``
    exists and has ≥ 1 round."""
    out: list[list[float]] = []
    for run_dir in sorted(MBPP.glob(pattern)):
        loop = run_dir / "loop.json"
        if not loop.exists():
            continue
        try:
            data = json.loads(loop.read_text())
        except Exception:  # noqa: BLE001 — partial write
            continue
        rounds = data.get("rounds") or []
        if not rounds:
            continue
        out.append([r["eval_pass_at_1"] for r in rounds])
    return out


def _pad(curves: list[list[float]]) -> np.ndarray | None:
    """Stack curves into an (n_seeds, n_rounds) array, truncated to
    the shortest curve so mean/std are well-defined. Returns None if
    no curves."""
    if not curves:
        return None
    n = min(len(c) for c in curves)
    if n == 0:
        return None
    return np.array([c[:n] for c in curves])


def draw() -> None:
    fig, ax = plt.subplots(figsize=(8.0, 4.8))

    for name, color, pattern in CONDITIONS:
        arr = _pad(_load_curves(pattern))
        if arr is None or arr.shape[0] == 0:
            continue
        rounds = np.arange(arr.shape[1])
        mean = arr.mean(axis=0)
        std = arr.std(axis=0) if arr.shape[0] > 1 else np.zeros_like(mean)
        ax.plot(
            rounds, mean,
            color=color, lw=1.8,
            label=name,
        )
        if arr.shape[0] > 1:
            ax.fill_between(
                rounds, mean - std, mean + std,
                color=color, alpha=0.15, linewidth=0,
            )

    ax.set_xlabel("Round")
    ax.set_ylabel("Held-out pass@1")
    ax.set_title(
        "Ratchet on MBPP+ hard-100: mean over 3 seeds (±1 std band)",
        fontsize=11,
    )
    ax.grid(True, alpha=0.3, linewidth=0.5)
    ax.legend(loc="upper left", fontsize=8.5, frameon=True)
    ax.set_xlim(left=0)
    # Tight y-lim around the observed range on MBPP+ hard-100:
    # A1 floor drifts at 0.15-0.35, full system peaks near 0.70.
    ax.set_ylim(0.10, 0.80)

    fig.tight_layout()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = OUT_DIR / f"learning_curves.{ext}"
        fig.savefig(path, dpi=300, bbox_inches="tight")
        print(f"  wrote {path}")
    plt.close(fig)


if __name__ == "__main__":
    draw()
