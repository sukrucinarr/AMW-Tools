"""Confidence intervals for transition counts, by bootstrapping over problems.

Every headline in this project is a count — learned, corrupted, CLR, Expansion Rate — and
counts on a few hundred problems carry uncertainty that a bare number hides. F42 already
showed the cost of ignoring this: a CLR of 1.18 that looked like "destroys more than it
creates" was a 13-vs-11 split, entirely consistent with a true ratio of 1.

There are two independent sources of uncertainty and they need different instruments:

- **Which problems we happened to evaluate.** Answered here, by resampling problems with
  replacement from a completed run. Costs nothing — it reuses the records we already paid
  for — and it is the right instrument for "is 149 learned meaningfully different from
  145?", because both runs saw the same problems.
- **Which training seed we happened to draw.** Bootstrap cannot see this: every resample
  reuses the same trained checkpoints. Only re-running with a different seed measures it.

Reporting one and calling it "the" confidence interval would overstate precision, so both
are reported and labelled.

    python -m ledger.uncertainty --runs star-hbl,ttrl-hbl
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass

from .config import RUNS_DIR
from .ledger import SOLVED, UNSOLVED, build_ledger
from .records import MODE_SAMPLED


@dataclass(slots=True)
class Interval:
    point: float | None
    lo: float
    hi: float

    def __str__(self) -> str:
        point = "n/a" if self.point is None else f"{self.point:.3f}"
        return f"{point} [{self.lo:.3f}, {self.hi:.3f}]"


@dataclass(slots=True)
class BootstrapResult:
    run_id: str
    n_problems: int
    n_resamples: int
    learned: Interval
    corrupted: Interval
    clr: Interval
    net: Interval


def bootstrap_run(
    run_id: str, *, n_resamples: int = 2000, seed: int = 0, alpha: float = 0.05
) -> BootstrapResult:
    """Percentile bootstrap over problems for one completed audit."""
    summary = build_ledger(RUNS_DIR / run_id / "records.jsonl", mode=MODE_SAMPLED)

    # Reduce each problem to its endpoint transition once, then resample those labels.
    # Rebuilding the ledger per resample would be correct but needlessly slow.
    outcomes: list[int] = []  # +1 learned, -1 corrupted, 0 neither
    for traj in summary.trajectories:
        if traj.state_first == UNSOLVED and traj.state_last == SOLVED:
            outcomes.append(1)
        elif traj.state_first == SOLVED and traj.state_last == UNSOLVED:
            outcomes.append(-1)
        else:
            outcomes.append(0)

    n = len(outcomes)
    rng = random.Random(seed)
    learned_s: list[float] = []
    corrupted_s: list[float] = []
    clr_s: list[float] = []
    net_s: list[float] = []

    for _ in range(n_resamples):
        draw = [outcomes[rng.randrange(n)] for _ in range(n)]
        learned = sum(1 for x in draw if x == 1)
        corrupted = sum(1 for x in draw if x == -1)
        learned_s.append(learned)
        corrupted_s.append(corrupted)
        net_s.append(learned - corrupted)
        if learned:
            clr_s.append(corrupted / learned)

    def interval(samples: list[float], point: float | None) -> Interval:
        if not samples:
            return Interval(point, float("nan"), float("nan"))
        ordered = sorted(samples)
        lo = ordered[int(alpha / 2 * len(ordered))]
        hi = ordered[min(len(ordered) - 1, int((1 - alpha / 2) * len(ordered)))]
        return Interval(point, lo, hi)

    return BootstrapResult(
        run_id=run_id,
        n_problems=n,
        n_resamples=n_resamples,
        learned=interval(learned_s, summary.learned_endpoint),
        corrupted=interval(corrupted_s, summary.corrupted_endpoint),
        clr=interval(clr_s, summary.clr),
        net=interval(net_s, summary.net_learned),
    )


def overlap(a: Interval, b: Interval) -> bool:
    """Do two intervals overlap? A crude but honest separation check."""
    return not (a.hi < b.lo or b.hi < a.lo)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default="star-hbl,ttrl-hbl")
    parser.add_argument("--resamples", type=int, default=2000)
    args = parser.parse_args()

    run_ids = [r.strip() for r in args.runs.split(",") if r.strip()]
    results = []
    print(f"\n{'=' * 78}")
    print("BOOTSTRAP CIs over problems (95%) — training-seed variance NOT included")
    print(f"{'=' * 78}\n")
    for run_id in run_ids:
        try:
            result = bootstrap_run(run_id, n_resamples=args.resamples)
        except (FileNotFoundError, ValueError):
            continue
        results.append(result)
        print(f"{result.run_id}  (n={result.n_problems}, {result.n_resamples} resamples)")
        print(f"  learned    {result.learned}")
        print(f"  corrupted  {result.corrupted}")
        print(f"  net        {result.net}")
        print(f"  CLR        {result.clr}\n")

    if len(results) == 2:
        a, b = results
        same = overlap(a.clr, b.clr)
        print(
            f"CLR intervals {'OVERLAP' if same else 'are DISJOINT'} — "
            f"{'no separation on problem-sampling uncertainty alone' if same else 'separated'}"
        )
    print()


if __name__ == "__main__":
    main()
