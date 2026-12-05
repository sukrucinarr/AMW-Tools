"""Robustness of the ledger to the choices that are not the model.

Five questions a reader is entitled to ask, each answered from records already on disk:

  * Is F5's seed reversal a seed effect, or an evaluation-set effect? Seed 0 ran on
    1,163 problems and seeds 1-2 on a 175-problem subsample, so the published
    comparison confounds the two. Restricting seed 0 to the same 175 problems is free.
  * Equation 3 carries state forward through intermediate checkpoints and falls back to
    a midpoint rule at t=0, so the "endpoint" CLR is not purely an endpoint quantity.
    How much does that matter?
  * How much does a *measured* frozen floor add over the *analytic* binomial null that
    prior work uses? Answered by parametric bootstrap at each problem's observed base
    rate, which is exactly what an analytic null assumes.
  * The single-decode headline is a ratio of two single-digit counts. Report the rate
    with an interval instead.
  * Effect-size gates, recomputed against the honest frozen envelope from `nulls.py`
    rather than the single-pair 0.188.

    python analysis/robustness.py

Writes `cache/robustness.json`.
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

from audit import cells, wilson
from nulls import BASE_EVALS, _walk, base_evaluations

OUT = Path(__file__).resolve().parent / "cache" / "robustness.json"

BAND_ARMS = {"STaR": "star-hbl", "majority-vote SFT": "ttrl-hbl",
             "distillation": "distill-hbl"}
SEED_RUNS = {"STaR": ["star-hbl", "star-seed1", "star-seed2"],
             "majority-vote SFT": ["ttrl-hbl", "ttrl-seed1", "ttrl-seed2"]}
BAND_FLOOR = "noop-tinker-hardband-l-Qwen3-8B-n1163k128"


def rates(run_id: str, problems: set[str] | None = None):
    """{problem: [rate at each checkpoint]}, optionally restricted to a problem subset."""
    d = cells(run_id)
    checkpoints = sorted({t for t, _ in d})
    out = {}
    for (t, p), v in d.items():
        if problems is not None and p not in problems:
            continue
        if v[0]:
            out.setdefault(p, {})[t] = v[1] / v[0]
    return {p: [by_t[t] for t in checkpoints] for p, by_t in out.items()
            if len(by_t) == len(checkpoints)}


def count_transitions(sequences: dict[str, list[float]], rule: str,
                      z: float = 2.0, k: int = 128) -> tuple[int, int]:
    """(learned, corrupted) under one of three discretisation rules.

    `hysteresis`      Eq. 3 as implemented: walk every checkpoint, carry state through the
                      dead band, midpoint fallback at t=0.
    `endpoint_band`   the band, but applied to the two endpoints only — no intermediate
                      checkpoint can carry a state.
    `endpoint_plain`  no band at all: solved iff the solve rate is at least one half.
    """
    learned = corrupted = 0
    for seq in sequences.values():
        if rule == "hysteresis":
            states = _walk(seq, z, k)
            first, last = states[0], states[-1]
        elif rule == "endpoint_band":
            states = _walk([seq[0], seq[-1]], z, k)
            first, last = states[0], states[-1]
        elif rule == "endpoint_plain":
            first = "solved" if seq[0] >= 0.5 else "unsolved"
            last = "solved" if seq[-1] >= 0.5 else "unsolved"
        else:
            raise ValueError(f"unknown rule {rule!r}")
        if first == "unsolved" and last == "solved":
            learned += 1
        elif first == "solved" and last == "unsolved":
            corrupted += 1
    return learned, corrupted


def seed_comparison_matched() -> dict:
    """Every seed on the same 175 problems, so seed is the only thing that varies."""
    subsample = set(rates("star-seed1"))
    out = {}
    for method, runs in SEED_RUNS.items():
        rows = []
        for i, run_id in enumerate(runs):
            full = rates(run_id)
            matched = rates(run_id, problems=subsample)
            l_full, c_full = count_transitions(full, "hysteresis")
            l_m, c_m = count_transitions(matched, "hysteresis")
            rows.append({
                "seed": i,
                "run_id": run_id,
                "n_full": len(full),
                "clr_full": c_full / l_full if l_full else None,
                "n_matched": len(matched),
                "learned_matched": l_m,
                "corrupted_matched": c_m,
                "clr_matched": c_m / l_m if l_m else None,
            })
        out[method] = rows
    return out


def rule_sensitivity() -> dict:
    """The same runs under all three discretisation rules."""
    out = {}
    for name, run_id in list(BAND_ARMS.items()) + [("frozen floor", BAND_FLOOR)]:
        seq = rates(run_id)
        out[name] = {rule: dict(zip(("learned", "corrupted"),
                                    count_transitions(seq, rule)))
                     for rule in ("hysteresis", "endpoint_band", "endpoint_plain")}
    return out


def analytic_null(benchmark: str = "band", trials: int = 200, seed: int = 0) -> dict:
    """The binomial null prior work computes, simulated on the same problems.

    Each problem's success probability is fixed at its pooled base estimate and two
    independent k=128 evaluations are drawn. This is precisely the model an analytic
    unchanged-policy null assumes, so the gap between it and the measured floor is what
    the measured floor buys — decoding nondeterminism, service drift and everything else
    a binomial cannot express.
    """
    evaluations = base_evaluations(benchmark)
    problems = sorted(next(iter(evaluations.values())))
    pooled = {p: (sum(evaluations[e][p][0] for e in evaluations),
                  sum(evaluations[e][p][1] for e in evaluations)) for p in problems}
    k = next(iter(evaluations.values()))[problems[0]][0]

    rng = random.Random(seed)
    learned, corrupted, envelopes = [], [], []
    for _ in range(trials):
        simulated = {}
        for p in problems:
            n, c = pooled[p]
            q = c / n
            a = sum(1 for _ in range(k) if rng.random() < q) / k
            b = sum(1 for _ in range(k) if rng.random() < q) / k
            simulated[p] = [a, b]
        l, c = count_transitions(simulated, "hysteresis", k=k)
        learned.append(l)
        corrupted.append(c)
        envelopes.append(max(abs(v[1] - v[0]) for v in simulated.values()))

    def summary(values):
        s = sorted(values)
        return {"median": s[len(s) // 2], "p95": s[int(0.95 * len(s))], "max": s[-1]}

    return {"benchmark": benchmark, "trials": trials, "k": k,
            "learned": summary(learned), "corrupted": summary(corrupted),
            "envelope": summary(envelopes)}


def greedy_rate_with_interval() -> dict:
    """The single-decode headline as a rate with an interval, not a ratio of counts."""
    out = {}
    for benchmark, floor_run in (("math500", "noop-tinker-Qwen3-8B-n200k128"),
                                 ("aime", "noop-tinker-aime-Qwen3-8B-n60k128"),
                                 ("band", BAND_FLOOR)):
        d = cells(floor_run)
        checkpoints = sorted({t for t, _ in d})
        problems = sorted({p for _, p in d})
        changed = learned = corrupted = 0
        for p in problems:
            verdicts = [d[(t, p)][2] for t in checkpoints if d.get((t, p))]
            verdicts = [v for v in verdicts if v >= 0]
            if len(verdicts) < 2:
                continue
            if verdicts[0] != verdicts[-1]:
                changed += 1
                if verdicts[-1]:
                    learned += 1
                else:
                    corrupted += 1
        lo, hi = wilson(changed, len(problems))
        out[benchmark] = {"n_problems": len(problems), "changed": changed,
                          "rate": changed / len(problems), "wilson95": [lo, hi],
                          "learned": learned, "corrupted": corrupted,
                          "clr": corrupted / learned if learned else None}
    return out


def effect_sizes(envelope: float) -> dict:
    """Corruption counts surviving a gate set by the honest frozen envelope."""
    out = {}
    for name, run_id in BAND_ARMS.items():
        seq = rates(run_id)
        drops = []
        for values in seq.values():
            states = _walk(values, 2.0, 128)
            if states[0] == "solved" and states[-1] == "unsolved":
                drops.append(values[0] - values[-1])
        drops.sort()
        out[name] = {
            "corrupted": len(drops),
            "beyond_0.2": sum(1 for d in drops if d > 0.2),
            f"beyond_{envelope}": sum(1 for d in drops if d > envelope),
            "median_drop": drops[len(drops) // 2] if drops else None,
            "max_drop": drops[-1] if drops else None,
        }
    return out


def main() -> None:
    nulls = json.loads((Path(__file__).resolve().parent / "cache" / "nulls.json").read_text())
    envelope = nulls["band"]["two_checkpoint"]["envelope"]

    report = {
        "seed_comparison_matched": seed_comparison_matched(),
        "rule_sensitivity": rule_sensitivity(),
        "analytic_null_band": analytic_null("band"),
        "analytic_null_aime": analytic_null("aime", trials=400),
        "greedy_rate": greedy_rate_with_interval(),
        "effect_sizes": effect_sizes(envelope),
        "envelope_used": envelope,
    }
    OUT.write_text(json.dumps(report, indent=1))

    print("seed comparison on the matched 175-problem subsample")
    for method, rows in report["seed_comparison_matched"].items():
        cells_ = "  ".join(
            f"s{r['seed']}: {r['clr_matched']:.2f} ({r['learned_matched']}L/"
            f"{r['corrupted_matched']}C)" if r["clr_matched"] is not None else
            f"s{r['seed']}: n/a" for r in rows)
        published = "  ".join(f"s{r['seed']}: {r['clr_full']:.2f}" for r in rows
                              if r["clr_full"] is not None)
        print(f"  {method:20s} matched {cells_}")
        print(f"  {'':20s} as published {published}")

    print("\ndiscretisation rule (band, learned/corrupted)")
    for name, block in report["rule_sensitivity"].items():
        row = "   ".join(f"{rule}: {v['learned']}/{v['corrupted']}"
                         for rule, v in block.items())
        print(f"  {name:20s} {row}")

    print("\nanalytic binomial null vs the measured frozen floor")
    for key in ("analytic_null_band", "analytic_null_aime"):
        a = report[key]
        measured = nulls[a["benchmark"]]["two_checkpoint"]
        print(f"  {a['benchmark']:8s} analytic  learned median {a['learned']['median']}, "
              f"corrupted median {a['corrupted']['median']}, "
              f"envelope median {a['envelope']['median']:.3f}")
        print(f"  {'':8s} measured  learned median {measured['learned']['median']:.0f}, "
              f"corrupted median {measured['corrupted']['median']:.0f}, "
              f"envelope {measured['envelope']:.3f}")

    print("\nA10 single-decode floor as a rate")
    for benchmark, g in report["greedy_rate"].items():
        lo, hi = g["wilson95"]
        print(f"  {benchmark:8s} {g['changed']}/{g['n_problems']} = {g['rate']:.1%} "
              f"[{lo:.1%}, {hi:.1%}]   (learned {g['learned']}, corrupted {g['corrupted']})")

    print(f"\nA12 corruption effect sizes against the measured envelope {envelope}")
    for name, e in report["effect_sizes"].items():
        print(f"  {name:20s} {e['corrupted']} corrupted; "
              f"{e['beyond_0.2']} beyond 0.2; {e[f'beyond_{envelope}']} beyond {envelope}; "
              f"median drop {e['median_drop']:.3f}")

    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
