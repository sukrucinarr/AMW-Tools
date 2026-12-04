# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Render the SWE-bench learning-curve figure.

Same structure as plot_learning_curves.py (MBPP+) but reads from
results/swebench/ (or a custom dir) and plots condition curves.

Usage:
    # Original direct-LLM runs
    python scripts/plot_swebench_curves.py

    # Claude Code CLI runs
    python scripts/plot_swebench_curves.py \
        --results-dir results/swebench_cc \
        --conditions 'Default:#2C7FB8:*_full_s*' 'A1 no injection:#E91E63:*_a1_no_injection_s*' \
        --output swebench_cc_curves \
        --title 'Claude Code on SWE-bench hard-150'
"""

from __future__ import annotations

import argparse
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
OUT_DIR = REPO_ROOT / "results" / "figures"

DEFAULT_RESULTS_DIR = REPO_ROOT / "results" / "swebench"
DEFAULT_CONDITIONS = [
    ("Default", "#2C7FB8", "*_full_s*"),
    ("A5 no canonicalisation", "#E91E63", "*_a5_no_canon_s*"),
]


def _parse_condition(s: str) -> tuple[str, str, str]:
    parts = s.split(":")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            f"condition must be 'label:color:pattern', got: {s}"
        )
    return (parts[0], parts[1], parts[2])


def _load_curves(results_dir: Path, pattern: str) -> list[list[float]]:
    out: list[list[float]] = []
    for run_dir in sorted(results_dir.glob(pattern)):
        loop = run_dir / "loop.json"
        if not loop.exists():
            continue
        try:
            data = json.loads(loop.read_text())
        except Exception:
            continue
        rounds = data.get("rounds") or []
        if not rounds:
            continue
        out.append([r["eval_pass_at_1"] for r in rounds])
    return out


def _pad(curves: list[list[float]]) -> np.ndarray | None:
    if not curves:
        return None
    n = min(len(c) for c in curves)
    if n == 0:
        return None
    return np.array([c[:n] for c in curves])


def draw(
    results_dir: Path,
    conditions: list[tuple[str, str, str]],
    output_stem: str,
    title: str | None,
) -> None:
    fig, ax = plt.subplots(figsize=(8.0, 4.8))

    for name, color, pattern in conditions:
        arr = _pad(_load_curves(results_dir, pattern))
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
        title or "Ratchet on SWE-bench hard-150: mean over 3 seeds (±1 std band)",
        fontsize=11,
    )
    ax.grid(True, alpha=0.3, linewidth=0.5)
    ax.legend(loc="upper left", fontsize=8.5, frameon=True)
    ax.set_xlim(left=0)
    ax.set_ylim(0.0, 0.50)

    fig.tight_layout()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = OUT_DIR / f"{output_stem}.{ext}"
        fig.savefig(path, dpi=300, bbox_inches="tight")
        print(f"  wrote {path}")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="plot_swebench_curves",
        description="Plot SWE-bench learning curves from loop.json files",
    )
    parser.add_argument(
        "--results-dir", type=Path, default=DEFAULT_RESULTS_DIR,
        help="directory containing run subdirectories with loop.json",
    )
    parser.add_argument(
        "--conditions", nargs="+", default=None,
        help="'label:color:glob_pattern' per condition",
    )
    parser.add_argument(
        "--output", default="swebench_curves",
        help="output filename stem (without extension)",
    )
    parser.add_argument("--title", default=None)
    args = parser.parse_args()

    if args.conditions:
        conditions = [_parse_condition(c) for c in args.conditions]
    else:
        conditions = DEFAULT_CONDITIONS

    draw(args.results_dir, conditions, args.output, args.title)


if __name__ == "__main__":
    main()
