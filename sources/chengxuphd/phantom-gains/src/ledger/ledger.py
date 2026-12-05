"""The corruption ledger: per-problem state transitions, CLR, and Expansion Rate.

Everything here is a pure function of the append-only records in `records.py`. No
model is called, no sampling happens. That separation is deliberate: sampling is not
reproducible, but the analysis on top of stored samples must be, so a released record
file recomputes to identical numbers forever.

Two methodological choices differ from the original proposal sketch, both to remove
seed-fragility (Section 5, F5):

1. `pass@1` is an *estimator*, not a fixed-seed draw. The per-problem solve rate p̂ is
   the mean correctness over the k sampled generations. A single seeded sample would
   make every transition hostage to sampling nondeterminism on both vLLM and Tinker.

2. States are discretised with a **hysteresis dead-band** around p̂ = 0.5, sized from
   the sampling standard error at k. A problem sitting near the threshold therefore
   holds its previous state rather than flickering, so the transitions we count are
   the ones that survived noise. The no-op control measures what is left.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal, Sequence

from .records import MODE_GREEDY, MODE_SAMPLED, SampleRecord, read_records

State = Literal["solved", "unsolved"]
SOLVED: State = "solved"
UNSOLVED: State = "unsolved"

# Mutually exclusive per-problem trajectory labels. Together they partition every
# problem in a run exactly once.
LABELS = (
    "stable_correct",
    "stable_incorrect",
    "learned",
    "corrupted",
    "recovered",
    "transient",
    "oscillating",
)
Label = Literal[
    "stable_correct",
    "stable_incorrect",
    "learned",
    "corrupted",
    "recovered",
    "transient",
    "oscillating",
]

OSCILLATION_MIN_CHANGES = 3  # per the proposal's definition

# Below this, the noise band (see `StateBand.from_k`) is so wide that a run reports
# near-zero transitions regardless of what the model did — a false "clean" result.
MIN_USEFUL_K = 16


@dataclass(frozen=True, slots=True)
class StateBand:
    """Dead-band around the pass@1 threshold.

    `theta_lo` and `theta_hi` bracket the region in which a problem's state is treated
    as unresolved and carried forward from the previous checkpoint.
    """

    theta_lo: float = 0.5
    theta_hi: float = 0.5

    @classmethod
    def from_k(cls, k: int, z: float = 2.0, center: float = 0.5) -> StateBand:
        """Band sized from the worst-case sampling standard error at k samples.

        se is maximised at p = 0.5, where se = sqrt(0.25 / k). A z-wide band there
        covers ordinary binomial jitter, so states only flip on real movement. With
        k = 128 and z = 2 this is roughly +/- 0.088.

        The band widens as k shrinks, and below k ~= 16 it swallows so much of [0, 1]
        that transitions become nearly undetectable — at k = 2 it covers the entire
        range and *no* problem can ever change state. `is_degenerate` flags that case;
        `MIN_USEFUL_K` is the smallest k worth running a ledger on.
        """
        if k < 1:
            raise ValueError(f"k must be >= 1, got {k}")
        if k == 1:
            return cls(center, center)  # greedy: no band is meaningful
        half = z * math.sqrt(0.25 / k)
        return cls(max(0.0, center - half), min(1.0, center + half))

    @property
    def width(self) -> float:
        return self.theta_hi - self.theta_lo

    @property
    def is_degenerate(self) -> bool:
        """True when the dead-band covers all of [0, 1] and nothing can ever flip."""
        return self.width >= 1.0

    def classify(self, p_hat: float, previous: State | None) -> State:
        if p_hat >= self.theta_hi:
            return SOLVED
        if p_hat < self.theta_lo:
            return UNSOLVED
        # Inside the dead-band: hold the previous state; at t=0 fall back to the midpoint.
        if previous is not None:
            return previous
        return SOLVED if p_hat >= 0.5 else UNSOLVED


@dataclass(slots=True)
class CheckpointStats:
    """Aggregate of the k samples for one problem at one checkpoint."""

    checkpoint_t: int
    n_samples: int
    n_correct: int

    @property
    def p_hat(self) -> float:
        return self.n_correct / self.n_samples if self.n_samples else 0.0

    @property
    def solvable_at_k(self) -> bool:
        """Did any sample succeed? This is pass@k, the Expansion Rate primitive."""
        return self.n_correct > 0


@dataclass(slots=True)
class Trajectory:
    """One problem's history across checkpoints, plus its derived label."""

    problem_id: str
    checkpoints: list[CheckpointStats]
    states: list[State]
    label: Label
    n_changes: int
    corruption_events: int
    recovery_events: int

    @property
    def first(self) -> CheckpointStats:
        return self.checkpoints[0]

    @property
    def last(self) -> CheckpointStats:
        return self.checkpoints[-1]

    @property
    def state_first(self) -> State:
        return self.states[0]

    @property
    def state_last(self) -> State:
        return self.states[-1]


@dataclass(slots=True)
class LedgerSummary:
    """Headline numbers for one run under one sampling mode."""

    run_id: str
    method: str
    mode: str
    n_problems: int
    n_checkpoints: int
    band: StateBand
    label_counts: dict[str, int]

    # Endpoint accounting: state at t=0 vs state at t=T. Unambiguous and the headline.
    learned_endpoint: int
    corrupted_endpoint: int

    # Trajectory accounting: the proposal's stricter "stable thereafter" definitions.
    learned_trajectory: int
    corrupted_trajectory: int

    # Consolidation vs Expansion (pass@k, sampled mode only).
    base_unsolvable_at_k: int
    expanded_at_k: int
    learned_sharpened: int
    learned_expanded: int

    accuracy_first: float
    accuracy_last: float
    trajectories: list[Trajectory] = field(default_factory=list, repr=False)

    @staticmethod
    def _ratio(numerator: int, denominator: int) -> float | None:
        """None encodes an undefined ratio (empty denominator) rather than inf.

        Reported as "n/a" instead of silently becoming a huge number — a run that
        learns nothing at all is a qualitatively different result from one with a
        high CLR, and the two must not be confused in a table.
        """
        return numerator / denominator if denominator else None

    @property
    def clr(self) -> float | None:
        """Corruption-to-Learning Ratio, endpoint definition. > 1 destroys more than it creates."""
        return self._ratio(self.corrupted_endpoint, self.learned_endpoint)

    @property
    def clr_trajectory(self) -> float | None:
        return self._ratio(self.corrupted_trajectory, self.learned_trajectory)

    @property
    def expansion_rate(self) -> float | None:
        """Fraction of base-model-unsolvable problems that became solvable at k."""
        return self._ratio(self.expanded_at_k, self.base_unsolvable_at_k)

    @property
    def net_learned(self) -> int:
        return self.learned_endpoint - self.corrupted_endpoint

    @property
    def sharpening_fraction(self) -> float | None:
        """Of everything newly solved at pass@1, how much was already reachable at k?"""
        total = self.learned_sharpened + self.learned_expanded
        return self._ratio(self.learned_sharpened, total)


def aggregate(
    records: Iterable[SampleRecord], mode: str = MODE_SAMPLED
) -> dict[str, dict[str, dict[int, CheckpointStats]]]:
    """Fold raw samples into per-(run, problem, checkpoint) correctness counts."""
    counts: dict[str, dict[str, dict[int, list[int]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(lambda: [0, 0]))
    )
    for rec in records:
        if rec.mode != mode:
            continue
        slot = counts[rec.run_id][rec.problem_id][rec.checkpoint_t]
        slot[0] += 1
        slot[1] += int(rec.correct)

    return {
        run_id: {
            pid: {
                t: CheckpointStats(checkpoint_t=t, n_samples=n, n_correct=c)
                for t, (n, c) in sorted(by_t.items())
            }
            for pid, by_t in by_pid.items()
        }
        for run_id, by_pid in counts.items()
    }


def _label_trajectory(states: Sequence[State]) -> tuple[Label, int, int, int]:
    """Assign one mutually exclusive label, plus event counts.

    Priority order matters: constant trajectories are settled first, then oscillation,
    then the directional labels. Because a state sequence alternates, parity fixes the
    remaining cases — an odd number of changes ends opposite to where it started.
    """
    changes = [i for i in range(1, len(states)) if states[i] != states[i - 1]]
    n_changes = len(changes)
    corruption_events = sum(
        1 for i in changes if states[i - 1] == SOLVED and states[i] == UNSOLVED
    )
    recovery_events = 0
    seen_corruption = False
    for i in changes:
        if states[i - 1] == SOLVED and states[i] == UNSOLVED:
            seen_corruption = True
        elif seen_corruption:
            recovery_events += 1

    first, last = states[0], states[-1]

    if n_changes == 0:
        label: Label = "stable_correct" if first == SOLVED else "stable_incorrect"
    elif n_changes >= OSCILLATION_MIN_CHANGES:
        label = "oscillating"
    elif first == UNSOLVED and last == SOLVED:
        label = "learned"
    elif first == SOLVED and last == UNSOLVED:
        label = "corrupted"
    elif first == SOLVED and last == SOLVED:
        label = "recovered"  # dipped and came back
    else:
        label = "transient"  # rose and fell again; never held

    return label, n_changes, corruption_events, recovery_events


def build_ledger(
    records: Iterable[SampleRecord] | str | Path,
    *,
    run_id: str | None = None,
    mode: str = MODE_SAMPLED,
    band: StateBand | None = None,
    z: float = 2.0,
) -> LedgerSummary:
    """Compute the ledger for one run.

    `band` defaults to a dead-band sized from the observed sample count at t=0, so the
    caller does not have to keep k in sync by hand. Pass an explicit band to reuse one
    calibrated against a no-op control.
    """
    if isinstance(records, (str, Path)):
        records = list(read_records(records))
    else:
        records = list(records)

    method = next((r.method for r in records if run_id in (None, r.run_id)), "unknown")
    by_run = aggregate(records, mode=mode)
    if not by_run:
        raise ValueError(f"no records found for mode {mode!r}")
    if run_id is None:
        if len(by_run) > 1:
            raise ValueError(f"records span multiple runs {sorted(by_run)}; pass run_id")
        run_id = next(iter(by_run))
    problems = by_run[run_id]

    checkpoint_ids = sorted({t for by_t in problems.values() for t in by_t})
    if len(checkpoint_ids) < 2:
        raise ValueError(
            f"need >= 2 checkpoints to form transitions, got {checkpoint_ids}"
        )

    if band is None:
        k_at_zero = max(
            (by_t[checkpoint_ids[0]].n_samples for by_t in problems.values() if checkpoint_ids[0] in by_t),
            default=1,
        )
        band = StateBand.from_k(1 if mode == MODE_GREEDY else k_at_zero, z=z)
        if band.is_degenerate:
            raise ValueError(
                f"k={k_at_zero} gives a dead-band of {band.width:.2f} covering all of "
                f"[0, 1]: no problem can change state, so the ledger would report zero "
                f"transitions no matter what the model did. Use k >= {MIN_USEFUL_K}, or "
                f"pass an explicit narrower band if you know what you are doing."
            )

    trajectories: list[Trajectory] = []
    for pid in sorted(problems):
        by_t = problems[pid]
        missing = [t for t in checkpoint_ids if t not in by_t]
        if missing:
            # A problem evaluated at only some checkpoints cannot be given a
            # trajectory; dropping it silently would bias CLR, so refuse loudly.
            raise ValueError(f"problem {pid!r} missing checkpoints {missing}")
        stats = [by_t[t] for t in checkpoint_ids]

        states: list[State] = []
        previous: State | None = None
        for cs in stats:
            previous = band.classify(cs.p_hat, previous)
            states.append(previous)

        label, n_changes, corruptions, recoveries = _label_trajectory(states)
        trajectories.append(
            Trajectory(
                problem_id=pid,
                checkpoints=stats,
                states=states,
                label=label,
                n_changes=n_changes,
                corruption_events=corruptions,
                recovery_events=recoveries,
            )
        )

    label_counts = {label: 0 for label in LABELS}
    for traj in trajectories:
        label_counts[traj.label] += 1

    learned_endpoint = sum(
        1 for t in trajectories if t.state_first == UNSOLVED and t.state_last == SOLVED
    )
    corrupted_endpoint = sum(
        1 for t in trajectories if t.state_first == SOLVED and t.state_last == UNSOLVED
    )

    base_unsolvable = [t for t in trajectories if not t.first.solvable_at_k]
    expanded = [t for t in base_unsolvable if t.last.solvable_at_k]

    learned_traj = [
        t for t in trajectories if t.state_first == UNSOLVED and t.state_last == SOLVED
    ]
    # A problem already reachable at pass@k before evolution was sharpened, not learned:
    # the capability was in the base model's distribution and evolution moved mass onto it.
    learned_sharpened = sum(1 for t in learned_traj if t.first.solvable_at_k)
    learned_expanded = len(learned_traj) - learned_sharpened

    n = len(trajectories)
    return LedgerSummary(
        run_id=run_id,
        method=method,
        mode=mode,
        n_problems=n,
        n_checkpoints=len(checkpoint_ids),
        band=band,
        label_counts=label_counts,
        learned_endpoint=learned_endpoint,
        corrupted_endpoint=corrupted_endpoint,
        learned_trajectory=label_counts["learned"],
        corrupted_trajectory=label_counts["corrupted"],
        base_unsolvable_at_k=len(base_unsolvable),
        expanded_at_k=len(expanded),
        learned_sharpened=learned_sharpened,
        learned_expanded=learned_expanded,
        accuracy_first=sum(t.first.p_hat for t in trajectories) / n if n else 0.0,
        accuracy_last=sum(t.last.p_hat for t in trajectories) / n if n else 0.0,
        trajectories=trajectories,
    )


@dataclass(slots=True)
class NoiseFloor:
    """Apparent transitions measured on a no-op run, where the true answer is zero.

    Every claim in the paper is stated against this. A method whose corruption count
    does not clear the floor has not been shown to corrupt anything.
    """

    run_id: str
    mode: str
    n_problems: int
    apparent_learned: int
    apparent_corrupted: int
    apparent_any_change: int

    @property
    def rate(self) -> float:
        """Fraction of problems showing any spurious state change."""
        return self.apparent_any_change / self.n_problems if self.n_problems else 0.0

    def clears(self, count: int) -> bool:
        """Is an observed count above the largest spurious count we measured?"""
        return count > max(self.apparent_learned, self.apparent_corrupted)


def measure_noise_floor(summary: LedgerSummary) -> NoiseFloor:
    """Read a no-op run's ledger as a noise floor.

    The no-op control re-evaluates a frozen model at every checkpoint without applying
    any update, so all its transitions are sampling artifacts by construction.
    """
    return NoiseFloor(
        run_id=summary.run_id,
        mode=summary.mode,
        n_problems=summary.n_problems,
        apparent_learned=summary.learned_endpoint,
        apparent_corrupted=summary.corrupted_endpoint,
        apparent_any_change=sum(1 for t in summary.trajectories if t.n_changes > 0),
    )
