"""Ledger arithmetic shared by the figure scripts, computed from the cached counts.

This is a thin re-implementation of `ledger.compare` over the reduced cache, kept here so
that a reader can regenerate every figure with nothing but this directory and the cache.
The two implementations are checked against each other in `tests/`.

Cache layout: `{run_id: {"<checkpoint>|<problem_id>": [n_sampled, n_correct, greedy, n_trunc, n_gen]}}`
where `greedy` is 1, 0 or -1 (no greedy draw recorded) and `n_trunc` is counted over
every generation, sampled and greedy alike, matching the harness's own logging.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "cache" / "successes.json"

FLOORS = {                      # frozen-model control matched to each evaluation set
    "band": "noop-tinker-hardband-l-Qwen3-8B-n1163k128",
    "aime": "noop-tinker-aime-Qwen3-8B-n60k128",
    "math500": "noop-tinker-Qwen3-8B-n200k128",
    "pilot": "noop-tinker-hardband-Qwen3-8B-n112k128",
}

_cache: dict | None = None


def cells(run_id: str) -> dict[tuple[int, str], list[int]]:
    global _cache
    if _cache is None:
        _cache = json.loads(CACHE.read_text())
    out = {}
    for key, value in _cache[run_id].items():
        t, pid = key.split("|", 1)
        out[(int(t), pid)] = value
    return out


def axes_of(run_id: str):
    d = cells(run_id)
    return sorted({p for _, p in d}), sorted({t for t, _ in d})


def solve_rates(run_id: str, checkpoint: int | None = None):
    """Per-problem solve rate. With `checkpoint`, returns {problem: rate} for that one."""
    d = cells(run_id)
    problems, checkpoints = axes_of(run_id)
    if checkpoint is not None:
        return {p: d[(checkpoint, p)][1] / d[(checkpoint, p)][0]
                for p in problems if d.get((checkpoint, p)) and d[(checkpoint, p)][0]}
    pi = {(t, p): d[(t, p)][1] / d[(t, p)][0]
          for t in checkpoints for p in problems if d.get((t, p)) and d[(t, p)][0]}
    return problems, checkpoints, pi


def _states(values, z: float, k: int):
    hi, lo = 0.5 + z * math.sqrt(1 / (4 * k)), 0.5 - z * math.sqrt(1 / (4 * k))
    state = "solved" if (values[0] or 0) >= 0.5 else "unsolved"
    first = state
    for v in values[1:]:
        if v is None:
            continue
        if v >= hi:
            state = "solved"
        elif v < lo:
            state = "unsolved"
    return first, state


def ledger(run_id: str, z: float = 2.0, k: int = 128, mode: str = "sampled"):
    """Endpoint learned/corrupted sets under the hysteresis rule of Eq. 3.

    `mode="greedy"` reproduces the single-decode protocol the paper argues against: the
    state is the greedy draw itself, with no band and no averaging.
    """
    d = cells(run_id)
    problems, checkpoints = axes_of(run_id)
    learned, corrupted = [], []
    for p in problems:
        if mode == "greedy":
            seq = [d[(t, p)][2] for t in checkpoints if d.get((t, p))]
            seq = [v for v in seq if v >= 0]
            if len(seq) < 2:
                continue
            first, last = ("solved" if seq[0] else "unsolved"), ("solved" if seq[-1] else "unsolved")
        else:
            seq = [d[(t, p)][1] / d[(t, p)][0] if d.get((t, p)) and d[(t, p)][0] else None
                   for t in checkpoints]
            if seq[0] is None:
                continue
            first, last = _states(seq, z, k)
        if first == "unsolved" and last == "solved":
            learned.append(p)
        elif first == "solved" and last == "unsolved":
            corrupted.append(p)
    _, _, pi = solve_rates(run_id)
    return learned, corrupted, pi, problems, checkpoints


def floor_counts(run_id: str, mode: str = "sampled") -> tuple[int, int]:
    """(learned, corrupted) apparent transitions for a frozen-model control."""
    learned, corrupted, *_ = ledger(run_id, mode=mode)
    return len(learned), len(corrupted)


def accuracy(run_id: str):
    problems, checkpoints, pi = solve_rates(run_id)
    return [sum(pi[(t, p)] for p in problems) / len(problems) for t in checkpoints]


def expansion(run_id: str, m: int, end: int | None = None, start: int = 0):
    """(expanded, base-unreached) under the m-of-k criterion of Eq. 2."""
    d = cells(run_id)
    problems, checkpoints = axes_of(run_id)
    end = checkpoints[-1] if end is None else end
    base_zero = [p for p in problems if d.get((start, p)) and d[(start, p)][1] == 0]
    hit = [p for p in base_zero if d.get((end, p)) and d[(end, p)][1] >= m]
    return len(hit), len(base_zero)


def delta_pi(run_id: str):
    """Signed change in solve rate between the first and last checkpoint, per problem."""
    problems, checkpoints, pi = solve_rates(run_id)
    t0, tT = checkpoints[0], checkpoints[-1]
    return {p: pi[(tT, p)] - pi[(t0, p)] for p in problems
            if (t0, p) in pi and (tT, p) in pi}


def truncation_by_checkpoint(run_id: str) -> dict[int, float]:
    d = cells(run_id)
    problems, checkpoints = axes_of(run_id)
    out = {}
    for t in checkpoints:
        n = sum(d[(t, p)][4] for p in problems if d.get((t, p)))
        trunc = sum(d[(t, p)][3] for p in problems if d.get((t, p)))
        out[t] = trunc / n if n else 0.0
    return out


class Interval:
    __slots__ = ("point", "lo", "hi")

    def __init__(self, point, lo, hi):
        self.point, self.lo, self.hi = point, lo, hi


class Bootstrap:
    __slots__ = ("learned", "corrupted", "clr")

    def __init__(self, learned, corrupted, clr):
        self.learned, self.corrupted, self.clr = learned, corrupted, clr


def bootstrap(run_id: str, n_resamples: int = 4000, seed: int = 0) -> Bootstrap:
    """Percentile bootstrap over problems. Cannot see training-seed variance (see F5)."""
    learned, corrupted, _, problems, _ = ledger(run_id)
    label = {p: "." for p in problems}
    for p in learned:
        label[p] = "L"
    for p in corrupted:
        label[p] = "C"
    rng = random.Random(seed)
    ls, cs, rs = [], [], []
    for _ in range(n_resamples):
        draw = [label[rng.choice(problems)] for _ in problems]
        n_l, n_c = draw.count("L"), draw.count("C")
        ls.append(n_l)
        cs.append(n_c)
        if n_l:
            rs.append(n_c / n_l)
    def iv(point, samples):
        samples = sorted(samples)
        return Interval(point, samples[int(0.025 * len(samples))],
                        samples[int(0.975 * len(samples))])
    return Bootstrap(iv(len(learned), ls), iv(len(corrupted), cs),
                     iv(len(corrupted) / max(1, len(learned)), rs))


def bootstrap_clr(run_id: str, resamples: int = 4000, seed: int = 0):
    b = bootstrap(run_id, resamples, seed)
    return b.clr.lo, b.clr.hi


def clr_by_seed(method: str) -> list[float]:
    """CLR for one method across its three training seeds, computed from the records."""
    runs = {"STaR": ["star-hbl", "star-seed1", "star-seed2"],
            "TTRL": ["ttrl-hbl", "ttrl-seed1", "ttrl-seed2"]}[method]
    out = []
    for run in runs:
        learned, corrupted, *_ = ledger(run)
        out.append(len(corrupted) / len(learned) if learned else float("nan"))
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z**2 / n
    centre = p + z**2 / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return max(0.0, (centre - half) / d), min(1.0, (centre + half) / d)
