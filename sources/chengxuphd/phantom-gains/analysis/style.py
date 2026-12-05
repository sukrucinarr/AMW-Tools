"""Shared plotting style and data access for the paper's figures.

Every figure is generated from the released per-sample records, so no number in the paper
is transcribed by hand. Running any script here regenerates its PDF from the released records.

Design choices, all deliberate:
  * URW Nimbus Roman at 8-9pt. This is the same face the `times` LaTeX package sets the
    body in, so figure text is metrically identical to the paper around it. It is listed
    first so that the choice is deterministic rather than dependent on what happens to be
    installed on the machine that regenerates the figures.
  * A muted four-colour palette shared with the TikZ figure, distinguishable in greyscale
    by lightness ordering.
  * No top or right spine, hairline axes, no gridlines except where a reader must compare
    across a gap.
  * `bbox_inches='tight'` with near-zero padding — the paper controls whitespace, not the
    figure.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt

REPO = Path(__file__).resolve().parents[1]  # repo root; figures import it for data paths
RUNS = REPO / "results"
OUT = REPO / "figures"
sys.path.insert(0, str(REPO / "src"))

# Shared with fig_design.tex so the paper reads as one document.
AIME = "#35618F"
BAND = "#7A6E9B"
MATH = "#A9552F"
TEACH = "#3F7D62"
INK = "#2B2B2B"
RULE = "#9A9A9A"
FLOOR = "#B0B0B0"

PALETTE = {"star": MATH, "ttrl": AIME, "distill": TEACH, "floor": FLOOR}


def use_style() -> None:
    mpl.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Nimbus Roman", "Times New Roman", "Liberation Serif",
                       "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 8.5,
        "axes.labelsize": 8.5,
        "axes.titlesize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.edgecolor": INK,
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "legend.frameon": False,
        "figure.dpi": 200,
        "savefig.dpi": 200,
        "pdf.fonttype": 42,   # embed as TrueType so text stays selectable
        "ps.fonttype": 42,
    })


def _check_font() -> None:
    """Fail loudly if the resolved serif face is not Times-metric.

    The paper body is set by `\\usepackage{times}`, i.e. URW Nimbus Roman. If a machine
    regenerating these figures lacks it, matplotlib silently falls back to DejaVu Serif and
    every figure ships in a face that does not match the surrounding text --- which is easy
    to miss in a thumbnail and obvious in print. Install `fonts-urw-base35` (Debian) or
    `texlive-fonts-recommended`, or point `font.serif` at a local Times.
    """
    import matplotlib.font_manager as fm
    resolved = fm.FontProperties(family=mpl.rcParams["font.serif"]).get_name()
    if resolved not in {"Nimbus Roman", "Times New Roman", "Liberation Serif"}:
        print(f"  WARNING: figures will use {resolved!r}, not a Times-metric face; "
              f"they will not match the paper body. Install fonts-urw-base35.")


def save(fig, name: str) -> Path:
    _check_font()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.pdf"
    fig.savefig(path, bbox_inches="tight", pad_inches=0.012, transparent=False)
    plt.close(fig)
    print(f"  wrote {path.relative_to(REPO)}")
    return path


# --------------------------------------------------------------------------- data


def solve_rates(run_id: str, checkpoint: int = 0) -> dict[str, float]:
    """Per-problem solve rate at one checkpoint, from the sampled ledger."""
    from ledger.records import MODE_SAMPLED, read_records

    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for record in read_records(RUNS / run_id / "records.jsonl"):
        if record.checkpoint_t != checkpoint or record.mode != MODE_SAMPLED:
            continue
        counts[record.problem_id][0] += 1
        counts[record.problem_id][1] += int(record.correct)
    return {pid: c / n for pid, (n, c) in counts.items()}


def ledger(run_id: str, mode: str | None = None):
    from ledger.ledger import build_ledger
    from ledger.records import MODE_SAMPLED

    return build_ledger(RUNS / run_id / "records.jsonl", mode=mode or MODE_SAMPLED)


def floor_counts(run_id: str, mode: str | None = None, max_checkpoint: int = 1):
    """(learned, corrupted) for a no-op control, using its complete checkpoints."""
    from ledger.ledger import build_ledger, measure_noise_floor
    from ledger.records import MODE_SAMPLED, read_records

    records = [
        r for r in read_records(RUNS / run_id / "records.jsonl")
        if r.checkpoint_t <= max_checkpoint
    ]
    f = measure_noise_floor(build_ledger(records, mode=mode or MODE_SAMPLED))
    return f.apparent_learned, f.apparent_corrupted


def bootstrap(run_id: str, n_resamples: int = 4000):
    from ledger.uncertainty import bootstrap_run

    return bootstrap_run(run_id, n_resamples=n_resamples)


def truncation_by_checkpoint(run_id: str) -> dict[int, float]:
    from ledger.records import read_records

    counts: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for record in read_records(RUNS / run_id / "records.jsonl"):
        counts[record.checkpoint_t][0] += 1
        counts[record.checkpoint_t][1] += int(record.truncated)
    return {t: c / n for t, (n, c) in sorted(counts.items())}
