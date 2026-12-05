"""Empirical null distributions for every transition statistic.

The paper reports each frozen-model null as a single number: 4 learned / 5 corrupted on
the band, ER_1 = 0.280 and ER_2 = 0.000 on AIME, a maximum frozen solve-rate movement of
0.188. Each of those is *one* realisation of a stochastic quantity, which is exactly the
error the paper warns about one level up. The remedy is repeated frozen controls, and
buying them would cost about $550.

They are already paid for. Every arm's checkpoint 0 is an independent k=128 evaluation of
the same untrained model, and the no-op control contributes two more, so each benchmark
carries four or five independent frozen evaluations sitting in records we already have.
Any ordered pair of them is a complete two-checkpoint no-op experiment, and any ordering
of four is a no-op experiment design-matched to an arm's four checkpoints.

This module enumerates those and reports the resulting distributions. Nothing here samples
a model; it is a pure function of `cache/successes.json`.

    python analysis/nulls.py

Writes `cache/nulls.json` and prints the summary tables the paper quotes.
"""

from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

from audit import cells, wilson

OUT = Path(__file__).resolve().parent / "cache" / "nulls.json"

# Independent evaluations of the *untrained* backbone, per benchmark. A run's checkpoint 0
# is the base model by construction, so an arm contributes one and the no-op control two.
# Every entry evaluates the same weights on the same problems at the same k; they differ
# only in sampling, which is the whole point.
BASE_EVALS: dict[str, list[tuple[str, int]]] = {
    "band": [
        ("noop-tinker-hardband-l-Qwen3-8B-n1163k128", 0),
        ("noop-tinker-hardband-l-Qwen3-8B-n1163k128", 1),
        ("star-hbl", 0),
        ("ttrl-hbl", 0),
        ("distill-hbl", 0),
    ],
    # AIME accumulated eleven of these once the matched ladder was run: the no-op control
    # contributes two and every one of nine arms contributes its own checkpoint 0. This is
    # the paper's own recommendation applied to itself — the null costs nothing beyond
    # experiments already paid for, and 110 ordered pairs estimate it far better than one.
    "aime": [
        ("noop-tinker-aime-Qwen3-8B-n60k128", 0),
        ("noop-tinker-aime-Qwen3-8B-n60k128", 1),
        ("ttrl-aime", 0),
        ("distill-aime", 0),
        ("mvsft-aime-s0", 0),
        ("mvsft-aime-s1", 0),
        ("mvsft-aime-s2", 0),
        ("star-aime-s0", 0),
        ("distill-aime-s1", 0),
        ("distill-aime-s2", 0),
        ("ttrl-rl-aime", 0),
    ],
    "math500": [
        ("noop-tinker-Qwen3-8B-n200k128", 0),
        ("noop-tinker-Qwen3-8B-n200k128", 1),
        ("star-full", 0),
        ("ttrl-full", 0),
    ],
}

# Orderings of four base evaluations are capped so the band's 120 permutations do not
# dominate runtime; the cap is applied deterministically, in enumeration order.
MAX_ORDERINGS = 120


def base_evaluations(benchmark: str) -> dict[str, dict[str, tuple[int, int]]]:
    """{label: {problem: (n_samples, n_correct)}} for one benchmark's frozen evaluations."""
    out: dict[str, dict[str, tuple[int, int]]] = {}
    for run_id, t in BASE_EVALS[benchmark]:
        d = cells(run_id)
        label = f"{run_id}@t{t}"
        out[label] = {p: (v[0], v[1]) for (tt, p), v in d.items() if tt == t and v[0]}
    problems = set.intersection(*(set(v) for v in out.values()))
    return {label: {p: v[p] for p in sorted(problems)} for label, v in out.items()}


def _walk(rates: list[float], z: float, k: int) -> list[str]:
    """States over a checkpoint sequence under Eq. 3, including the t=0 midpoint rule.

    Mirrors `ledger.StateBand.classify`: inside the dead band a problem holds its previous
    state, and at t=0, where there is no previous state, it falls back to the midpoint.
    That fallback leaves the baseline unprotected by hysteresis, which is why a frozen
    model can register a transition on a movement smaller than the band is wide.
    """
    half = z * math.sqrt(1 / (4 * k))
    lo, hi = 0.5 - half, 0.5 + half
    states, previous = [], None
    for rate in rates:
        if rate >= hi:
            previous = "solved"
        elif rate < lo:
            previous = "unsolved"
        elif previous is None:
            previous = "solved" if rate >= 0.5 else "unsolved"
        states.append(previous)
    return states


def pair_ledger(
    evaluations: dict[str, dict[str, tuple[int, int]]],
    order: tuple[str, ...],
    z: float = 2.0,
    k: int = 128,
) -> dict:
    """One synthetic no-op experiment: the frozen model 'evolving' through `order`."""
    problems = sorted(evaluations[order[0]])
    learned = corrupted = changed = 0
    deltas = []
    for p in problems:
        rates = [evaluations[label][p][1] / evaluations[label][p][0] for label in order]
        states = _walk(rates, z, k)
        if states[0] == "unsolved" and states[-1] == "solved":
            learned += 1
        elif states[0] == "solved" and states[-1] == "unsolved":
            corrupted += 1
        if any(b != a for a, b in zip(states, states[1:])):
            changed += 1
        deltas.append(abs(rates[-1] - rates[0]))
    return {
        "order": list(order),
        "learned": learned,
        "corrupted": corrupted,
        "changed": changed,
        "n_problems": len(problems),
        "max_abs_delta": max(deltas),
        "median_abs_delta": sorted(deltas)[len(deltas) // 2],
        "p95_abs_delta": sorted(deltas)[int(0.95 * len(deltas))],
    }


def expansion_null(
    evaluations: dict[str, dict[str, tuple[int, int]]], m: int
) -> list[tuple[int, int]]:
    """ER_m over every ordered pair of frozen evaluations: (expanded, base-unreached)."""
    out = []
    for before, after in itertools.permutations(evaluations, 2):
        base_zero = [p for p, (_, c) in evaluations[before].items() if c == 0]
        hit = sum(1 for p in base_zero if evaluations[after][p][1] >= m)
        out.append((hit, len(base_zero)))
    return out


def expansion_cluster_bootstrap(
    evaluations: dict[str, dict[str, tuple[int, int]]],
    m: int,
    resamples: int = 4000,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile interval for the ER_m null, resampling *evaluations* rather than pairs.

    Ordered pairs drawn from four evaluations are not independent — each evaluation appears
    in six of them — so a Wilson interval over the pooled counts is too narrow. Resampling
    the evaluations themselves and recomputing the pooled rate over the pairs they induce
    keeps the dependence intact.
    """
    import random

    labels = list(evaluations)
    rng = random.Random(seed)
    rates = []
    for _ in range(resamples):
        drawn = [labels[rng.randrange(len(labels))] for _ in labels]
        hit = den = 0
        for i, before in enumerate(drawn):
            for j, after in enumerate(drawn):
                if i == j or before == after:
                    continue  # a pair of one evaluation with itself has no sampling noise
                base_zero = [p for p, (_, c) in evaluations[before].items() if c == 0]
                hit += sum(1 for p in base_zero if evaluations[after][p][1] >= m)
                den += len(base_zero)
        if den:
            rates.append(hit / den)
    if not rates:
        return 0.0, 0.0
    rates.sort()
    return rates[int(0.025 * len(rates))], rates[int(0.975 * len(rates))]


def _summarise(values: list[float]) -> dict:
    """None everywhere when there is nothing to summarise — the band has no expansion
    candidates by construction, so its ER_m null is vacuous rather than zero."""
    if not values:
        return {"min": None, "median": None, "max": None, "mean": None}
    ordered = sorted(values)
    return {
        "min": ordered[0],
        "median": ordered[len(ordered) // 2],
        "max": ordered[-1],
        "mean": sum(ordered) / len(ordered),
    }


def benchmark_report(benchmark: str, z: float = 2.0, k: int = 128) -> dict:
    evaluations = base_evaluations(benchmark)
    labels = list(evaluations)

    pairs = [pair_ledger(evaluations, order, z, k)
             for order in itertools.permutations(labels, 2)]

    orderings = list(itertools.permutations(labels, min(4, len(labels))))[:MAX_ORDERINGS]
    matched = [pair_ledger(evaluations, order, z, k) for order in orderings]

    n_problems = pairs[0]["n_problems"]
    report = {
        "benchmark": benchmark,
        "n_base_evaluations": len(labels),
        "base_evaluations": labels,
        "n_problems": n_problems,
        "two_checkpoint": {
            "n_experiments": len(pairs),
            "learned": _summarise([p["learned"] for p in pairs]),
            "corrupted": _summarise([p["corrupted"] for p in pairs]),
            "changed_rate": _summarise([p["changed"] / p["n_problems"] for p in pairs]),
            "max_abs_delta": _summarise([p["max_abs_delta"] for p in pairs]),
            "median_abs_delta": _summarise([p["median_abs_delta"] for p in pairs]),
            "p95_abs_delta": _summarise([p["p95_abs_delta"] for p in pairs]),
            "envelope": max(p["max_abs_delta"] for p in pairs),
        },
        # The arms run four checkpoints and the published floor only two, so the published
        # floor gives the null fewer chances to flip than the thing it bounds.
        "four_checkpoint_matched": {
            "n_experiments": len(matched),
            "learned": _summarise([m["learned"] for m in matched]),
            "corrupted": _summarise([m["corrupted"] for m in matched]),
            "changed_rate": _summarise([m["changed"] / m["n_problems"] for m in matched]),
        },
        "expansion": {},
    }

    for m in (1, 2, 3, 5):
        counts = expansion_null(evaluations, m)
        rates = [hit / den for hit, den in counts if den]
        total_hit = sum(hit for hit, _ in counts)
        total_den = sum(den for _, den in counts)
        lo, hi = wilson(total_hit, total_den)
        report["expansion"][f"m{m}"] = {
            "counts": [f"{hit}/{den}" for hit, den in counts],
            "rate": _summarise(rates),
            "pooled": f"{total_hit}/{total_den}",
            "pooled_rate": total_hit / total_den if total_den else 0.0,
            "pooled_wilson95": [lo, hi],
            "cluster_bootstrap95": list(expansion_cluster_bootstrap(evaluations, m))
            if total_den else [None, None],
        }
    return report


def main() -> None:
    reports = {b: benchmark_report(b) for b in BASE_EVALS}
    OUT.write_text(json.dumps(reports, indent=1))

    for benchmark, r in reports.items():
        two, four = r["two_checkpoint"], r["four_checkpoint_matched"]
        print(f"\n{'=' * 74}\n{benchmark}  —  {r['n_base_evaluations']} independent frozen "
              f"evaluations, {r['n_problems']} problems\n{'=' * 74}")
        print(f"  two-checkpoint nulls over {two['n_experiments']} ordered pairs")
        print(f"    learned    min {two['learned']['min']:.0f}  median "
              f"{two['learned']['median']:.0f}  max {two['learned']['max']:.0f}")
        print(f"    corrupted  min {two['corrupted']['min']:.0f}  median "
              f"{two['corrupted']['median']:.0f}  max {two['corrupted']['max']:.0f}")
        print(f"    changed    {two['changed_rate']['min']:.3%} – "
              f"{two['changed_rate']['max']:.3%} of problems")
        print(f"    envelope   max |dpi| over every pair: {two['envelope']:.3f}"
              f"   (median {two['median_abs_delta']['median']:.3f}, "
              f"p95 {two['p95_abs_delta']['median']:.3f})")
        print(f"  four-checkpoint design-matched nulls over {four['n_experiments']} orderings")
        print(f"    learned    median {four['learned']['median']:.0f}  max "
              f"{four['learned']['max']:.0f}   corrupted  median "
              f"{four['corrupted']['median']:.0f}  max {four['corrupted']['max']:.0f}")
        if r["expansion"]["m1"]["rate"]["max"] is None:
            print("  expansion null ER_m: no base-unreached problems (vacuous by construction)")
            continue
        print("  expansion null ER_m:")
        for m in (1, 2, 3, 5):
            e = r["expansion"][f"m{m}"]
            lo, hi = e["cluster_bootstrap95"]
            print(f"    m={m}  pooled {e['pooled']} = {e['pooled_rate']:.3f} "
                  f"[{lo:.3f}, {hi:.3f}] cluster-bootstrap   "
                  f"per-pair max {e['rate']['max']:.3f}")

    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
