"""Cross-method comparison table — always against the noise floor.

This module exists because of a near-miss. TTRL's greedy ledger reported CLR = 1.12 with
the annotation "destroys more than it creates" — the headline finding this whole project
is testing for. Its 9 corrupted problems are **exactly** the number a frozen model
produces on the same problems (Section 4.1, F1). The alarming reading was an artifact, and the audit
code said so in bold.

So no CLR is rendered here without its floor beside it, and no verdict is issued on a
count that does not clear the floor. A method has been shown to corrupt only if its
corruption exceeds what an unchanged model produces.

    python -m ledger.compare
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from .config import RUNS_DIR
from .ledger import build_ledger, measure_noise_floor
from .records import MODE_GREEDY, MODE_SAMPLED, read_records


def binomial_two_sided(k: int, n: int, p: float = 0.5) -> float:
    """Two-sided binomial p-value: could this learned/corrupted split come from CLR = 1?"""
    from math import comb

    if n == 0:
        return 1.0
    probs = [comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(x for x in probs if x <= probs[k] * (1 + 1e-9)))

# A floor is only valid for the benchmark it was measured on: different problems have
# different difficulty and therefore different sampling variance. Comparing an AIME run
# against the MATH-500 floor would be meaningless, so the mapping is explicit.
FLOOR_RUNS = {
    "math500": "noop-tinker-Qwen3-8B-n200k128",
    "aime": "noop-tinker-aime-Qwen3-8B-n60k128",
    "hardband": "noop-tinker-hardband-Qwen3-8B-n112k128",
    "hardband-l": "noop-tinker-hardband-l-Qwen3-8B-n1163k128",
}
DEFAULT_FLOOR_RUN = FLOOR_RUNS["math500"]
FLOOR_MAX_CHECKPOINT = 1  # the MATH-500 no-op was interrupted; checkpoints 0-1 complete

# Which floor each audited run must be measured against.
RUN_BENCHMARK = {
    "star-full": "math500",
    "ttrl-full": "math500",
    "ttrl-aime": "aime",
    "distill-aime": "aime",
    "ttrl-hardband": "hardband",
    "star-hardband": "hardband",
    "star-hbl": "hardband-l",
    "ttrl-hbl": "hardband-l",
    "distill-hbl": "hardband-l",
    # The matched AIME ladder. Every arm is evaluated on the same 60 problems as the
    # AIME floor, so that floor applies unchanged.
    "mvsft-aime-s0": "aime", "mvsft-aime-s1": "aime", "mvsft-aime-s2": "aime",
    "star-aime-s0": "aime", "distill-aime-s1": "aime", "distill-aime-s2": "aime",
    "ttrl-rl-aime": "aime", "ttrl-rl-aime-s1": "aime", "ttrl-rl-aime-s2": "aime",
    # Seed replicates and the policy-gradient band arm evaluate a 175-problem subsample of
    # the same band, so the band's floor applies; their counts are not comparable in
    # magnitude to the full-band arms, which is the confound Table 9 removes.
    "star-seed1": "hardband-l", "star-seed2": "hardband-l",
    "ttrl-seed1": "hardband-l", "ttrl-seed2": "hardband-l",
    "ttrl-rl-band175": "hardband-l",
}


def floor_for(run_id: str) -> str:
    """The floor run matching this audit's benchmark. Fails loudly on an unknown run."""
    benchmark = RUN_BENCHMARK.get(run_id)
    if benchmark is None:
        raise KeyError(
            f"no benchmark registered for run {run_id!r}; add it to RUN_BENCHMARK so it "
            f"cannot be silently compared against the wrong noise floor"
        )
    return FLOOR_RUNS[benchmark]


@dataclass(slots=True)
class MethodRow:
    run_id: str
    method: str
    learned: int
    corrupted: int
    clr: float | None
    sharpened: int
    newly_solved: int
    expansion_candidates: int
    expanded: int
    accuracy_first: float
    accuracy_last: float

    def verdict(self, floor_learned: int, floor_corrupted: int, alpha: float = 0.05) -> str:
        """What can actually be claimed, given the floor *and* the counts.

        Two gates, both necessary. A count must exceed the noise floor to be an effect at
        all, and a CLR must be *statistically* separable from 1 before "destroys more than
        it creates" can be said. TTRL on the hard band gives CLR = 1.18 from 13 corrupted
        against 11 learned — a split that a true ratio of exactly 1 produces 84% of the
        time. Reporting that as corruption outnumbering learning would repeat, with real
        transitions, the error the noise floor already caught twice with artifacts.
        """
        learns = self.learned > floor_learned
        corrupts = self.corrupted > floor_corrupted
        if not (learns or corrupts):
            return "no effect above noise"
        if not corrupts:
            return "learns; corruption not measurable"

        total = self.learned + self.corrupted
        p = binomial_two_sided(self.corrupted, total) if total else 1.0
        if self.clr is not None and self.clr > 1 and p < alpha:
            return f"corrupts MORE than it learns (p={p:.3f})"
        if self.clr is not None and self.clr > 1:
            return f"corrupts ≈ as much as it learns (CLR>1 n.s., p={p:.2f})"
        return "corrupts, but learns more"


def load_floor(run_id: str = DEFAULT_FLOOR_RUN, mode: str = MODE_SAMPLED):
    path = RUNS_DIR / run_id / "records.jsonl"
    records = [r for r in read_records(path) if r.checkpoint_t <= FLOOR_MAX_CHECKPOINT]
    return measure_noise_floor(build_ledger(records, mode=mode))


def load_method(run_id: str, mode: str = MODE_SAMPLED) -> MethodRow:
    path = RUNS_DIR / run_id / "records.jsonl"
    s = build_ledger(path, mode=mode)
    return MethodRow(
        run_id=run_id,
        method=s.method,
        learned=s.learned_endpoint,
        corrupted=s.corrupted_endpoint,
        clr=s.clr,
        sharpened=s.learned_sharpened,
        newly_solved=s.learned_sharpened + s.learned_expanded,
        expansion_candidates=s.base_unsolvable_at_k,
        expanded=s.expanded_at_k,
        accuracy_first=s.accuracy_first,
        accuracy_last=s.accuracy_last,
    )


def render(run_ids: list[str], mode: str = MODE_SAMPLED, floor_run: str | None = None) -> str:
    lines = [
        f"  {'method':<14}{'bench':>9}{'acc':>14}{'learn':>7}{'corr':>6}{'CLR':>7}"
        f"{'sharp':>8}   verdict",
        "  " + "-" * 86,
    ]
    for run_id in run_ids:
        try:
            row = load_method(run_id, mode)
            benchmark = RUN_BENCHMARK.get(run_id, "?")
            floor = load_floor(floor_run or floor_for(run_id), mode)
        except (FileNotFoundError, ValueError, KeyError):
            continue
        lines.append(
            f"  {'(floor:' + benchmark + ')':<14}{benchmark:>9}{'—':>14}"
            f"{floor.apparent_learned:>7}{floor.apparent_corrupted:>6}{'—':>7}{'—':>8}"
            f"   noise on this benchmark"
        )
        clr = "n/a" if row.clr is None else f"{row.clr:.2f}"
        # The sharpening split compares pass@1 movement against pass@k reachability, so
        # it is only defined when k > 1. In greedy mode "solvable at k" collapses to the
        # single sample, which would render a meaningless 0/14.
        if mode != MODE_SAMPLED:
            sharp = "n/a"
        else:
            sharp = f"{row.sharpened}/{row.newly_solved}" if row.newly_solved else "—"
        acc = f"{row.accuracy_first:.3f}->{row.accuracy_last:.3f}"
        lines.append(
            f"  {row.method:<14}{benchmark:>9}{acc:>14}{row.learned:>7}{row.corrupted:>6}"
            f"{clr:>7}{sharp:>8}   {row.verdict(floor.apparent_learned, floor.apparent_corrupted)}"
        )
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs",
        default="star-full,ttrl-full,star-hbl,ttrl-hbl,distill-hbl,"
                "star-aime-s0,mvsft-aime-s0,distill-aime")
    parser.add_argument("--floor-run", default=None)
    args = parser.parse_args()

    run_ids = [r.strip() for r in args.runs.split(",") if r.strip()]
    print(f"\n{'=' * 82}\nCROSS-METHOD AUDIT — every count stated against the noise floor\n{'=' * 82}")
    for mode in (MODE_SAMPLED, MODE_GREEDY):
        print()
        print(render(run_ids, mode, args.floor_run))
    print()


if __name__ == "__main__":
    main()
