"""A threshold-free expansion test, and its measured null.

`ER_m` asks whether a problem the base model never reached produces at least `m` correct
samples after evolution. Two things are wrong with it, and `nulls.py` measures both: the
threshold `m` is a free parameter fitted to one realisation of the null, and the
denominator — the base-unreached set — is itself selected on a noisy zero, so each arm
gets its own eligibility criterion and the arms are not comparable.

Both problems dissolve if the comparison is made per problem instead of per set:

  * pool every independent evaluation of the untrained model into one baseline (four
    evaluations on AIME, so 512 draws rather than 128), which removes the winner's-curse
    selection and gives every arm the same denominator;
  * test each problem's endpoint count against that baseline with a one-sided Fisher exact
    test, and control the false discovery rate across the benchmark.

No threshold, no tuned parameter, and the null is measurable the same way everything else
here is: hold out one base evaluation, call it the "after", and run the identical test.

    python analysis/expansion_test.py

Writes `cache/expansion_test.json` and prints the tables the paper quotes.
"""

from __future__ import annotations

import json
from math import comb
from pathlib import Path

from audit import cells
from nulls import BASE_EVALS, base_evaluations

OUT = Path(__file__).resolve().parent / "cache" / "expansion_test.json"

FDR_ALPHA = 0.05

# Arms whose final checkpoint is compared against the pooled untrained baseline. The band
# is omitted: it has no base-unreached problems by construction, so expansion is vacuous
# there whatever statistic is used.
# AIME uses the matched ladder (one stream, one volume), not the original arms, which
# differed in both. `ladder.py` reports every seed; this pair is seed 0 of each.
ARMS = {
    "aime": {"majority-vote SFT": "mvsft-aime-s0", "distillation": "distill-aime"},
    "math500": {"STaR": "star-full", "majority-vote SFT": "ttrl-full"},
}

# Strata over the pooled base rate. The first two are where expansion could occur at all;
# the third is where sharpening lives, and is reported to show the test is not simply
# insensitive.
STRATA = ((0, 0, "base 0"), (1, 5, "base 1-5"), (6, 10**9, "base >5"))


def fisher_one_sided(a: int, b: int, c: int, d: int) -> float:
    """P(row-1 successes >= a) under the hypergeometric null for [[a, b], [c, d]]."""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if n == 0 or c1 == 0:
        return 1.0
    total = comb(n, c1)
    return sum(comb(r1, x) * comb(r2, c1 - x) / total
               for x in range(a, min(r1, c1) + 1)
               if 0 <= c1 - x <= r2)


def benjamini_hochberg(pvalues: list[float], alpha: float = FDR_ALPHA) -> set[int]:
    """Indices of hypotheses rejected at FDR `alpha`."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    m = len(pvalues)
    cut = 0
    for rank, i in enumerate(order, 1):
        if pvalues[i] <= alpha * rank / m:
            cut = rank
    return {i for rank, i in enumerate(order, 1) if rank <= cut}


def pooled_baseline(benchmark: str, exclude: str | None = None):
    """{problem: (n_draws, n_correct)} over every independent evaluation of the base model."""
    evaluations = base_evaluations(benchmark)
    labels = [label for label in evaluations if label != exclude]
    problems = sorted(evaluations[labels[0]])
    return {
        p: (sum(evaluations[label][p][0] for label in labels),
            sum(evaluations[label][p][1] for label in labels))
        for p in problems
    }


def endpoint(run_id: str) -> dict[str, tuple[int, int]]:
    d = cells(run_id)
    last = max(t for t, _ in d)
    return {p: (v[0], v[1]) for (t, p), v in d.items() if t == last and v[0]}


def test_arm(base: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> dict:
    """Per-problem one-sided increase tests with BH-FDR, tabulated by base-rate stratum."""
    problems = sorted(set(base) & set(after))
    pvalues, rows = [], []
    for p in problems:
        kb, cb = base[p]
        ka, ca = after[p]
        pvalues.append(fisher_one_sided(ca, ka - ca, cb, kb - cb))
        rows.append({"problem": p, "base": f"{cb}/{kb}", "after": f"{ca}/{ka}",
                     "base_rate": cb / kb, "after_rate": ca / ka})
    significant = benjamini_hochberg(pvalues)

    by_stratum = {}
    for low, high, name in STRATA:
        members = [i for i, p in enumerate(problems) if low <= base[p][1] <= high]
        by_stratum[name] = {
            "n": len(members),
            "significant": sum(1 for i in members if i in significant),
        }
    for i, row in enumerate(rows):
        row["p"] = pvalues[i]
        row["significant"] = i in significant
    return {
        "n_problems": len(problems),
        "n_significant": len(significant),
        "by_stratum": by_stratum,
        "problems": sorted((r for r in rows if r["significant"]), key=lambda r: r["p"]),
    }


def null_arms(benchmark: str) -> list[dict]:
    """The same test with a held-out base evaluation standing in for an evolved model."""
    evaluations = base_evaluations(benchmark)
    out = []
    for label in evaluations:
        result = test_arm(pooled_baseline(benchmark, exclude=label), evaluations[label])
        result["held_out"] = label
        out.append(result)
    return out


def expansion_rate_sweep(base: dict[str, tuple[int, int]],
                         after: dict[str, tuple[int, int]]) -> dict[str, str]:
    """ER_m against the *pooled* baseline, for comparability with the published table."""
    unreached = [p for p, (_, c) in base.items() if c == 0]
    return {f"m{m}": f"{sum(1 for p in unreached if after[p][1] >= m)}/{len(unreached)}"
            for m in (1, 2, 3, 5)}


def mcnemar_exact(a_hits: set[str], b_hits: set[str]) -> dict:
    """Exact paired test on the same problems: how many detections flip each way.

    The arms are evaluated on identical problems, so the comparison is paired and Fisher's
    exact test — which assumes two independent groups — is the wrong instrument. Only the
    discordant pairs carry information.
    """
    b, c = len(a_hits - b_hits), len(b_hits - a_hits)
    n = b + c
    if n == 0:
        return {"a_only": 0, "b_only": 0, "p_one_sided": 1.0, "p_two_sided": 1.0,
                "favours": None}
    larger = max(b, c)
    one = sum(comb(n, i) for i in range(larger, n + 1)) / 2 ** n
    return {
        "a_only": b,
        "b_only": c,
        "p_one_sided": one,
        "p_two_sided": min(1.0, 2 * one),
        "favours": "a" if b > c else ("b" if c > b else None),
    }


def minimum_detectable_effect(base_draws: int = 512, k: int = 128,
                              alpha: float = FDR_ALPHA) -> dict:
    """Smallest endpoint count that is significant against a base of zero successes.

    This is what replaces a purchased dose-response ladder: the sensitivity of the test is
    an arithmetic property of the sampling budgets, not something that needs an experiment.
    """
    out = {}
    for base_correct in (0, 1, 2, 5):
        smallest = None
        for x in range(0, k + 1):
            if fisher_one_sided(x, k - x, base_correct, base_draws - base_correct) <= alpha:
                smallest = x
                break
        out[f"base_{base_correct}_of_{base_draws}"] = {
            # Raw per-test alpha. BH across the benchmark is stricter, so the counts that
            # actually survive in `arms[*].problems` are the operative sensitivity.
            "min_endpoint_successes_raw": smallest,
            "min_endpoint_rate_raw": smallest / k if smallest is not None else None,
        }
    return out


def by_year(base: dict[str, tuple[int, int]], result: dict) -> dict:
    """AIME 2025 was sat in February 2025, inside the backbone's March 2025 cutoff.

    Only the 2026 half of the benchmark is unambiguously uncontaminated, so the expansion
    evidence has to be reported split by year as well as pooled.
    """
    hits = {r["problem"] for r in result["problems"]}
    out = {}
    for year in ("2025", "2026"):
        members = [p for p in base if f"aime{year}/" in p]
        low = [p for p in members if base[p][1] <= 5]
        out[year] = {
            "n_problems": len(members),
            "significant": sum(1 for p in members if p in hits),
            "n_low_base": len(low),
            "significant_low_base": sum(1 for p in low if p in hits),
        }
    return out


def report(benchmark: str) -> dict:
    base = pooled_baseline(benchmark)
    draws = next(iter(base.values()))[0]
    arms = {}
    hits: dict[str, set[str]] = {}
    for name, run_id in ARMS[benchmark].items():
        after = endpoint(run_id)
        result = test_arm(base, after)
        result["run_id"] = run_id
        result["expansion_rate_pooled_baseline"] = expansion_rate_sweep(base, after)
        if benchmark == "aime":
            result["by_year"] = by_year(base, result)
        arms[name] = result
        hits[name] = {r["problem"] for r in result["problems"]}

    nulls = null_arms(benchmark)
    names = list(arms)
    paired = mcnemar_exact(hits[names[0]], hits[names[1]]) if len(names) == 2 else {}
    return {
        "benchmark": benchmark,
        "pooled_base_draws_per_problem": draws,
        "arms": arms,
        "null": {
            "n_held_out_evaluations": len(nulls),
            "n_significant": [n["n_significant"] for n in nulls],
            "by_stratum": [n["by_stratum"] for n in nulls],
        },
        "paired": {"arms": names, **paired},
        "minimum_detectable_effect": minimum_detectable_effect(draws),
    }


def main() -> None:
    reports = {b: report(b) for b in ARMS if b in BASE_EVALS}
    OUT.write_text(json.dumps(reports, indent=1))

    for benchmark, r in reports.items():
        print(f"\n{'=' * 74}\n{benchmark}  —  pooled baseline of "
              f"{r['pooled_base_draws_per_problem']} draws per problem\n{'=' * 74}")
        header = f"  {'arm':22s}" + "".join(f"{name:>12s}" for _, _, name in STRATA) + "   total"
        print(header)
        for name, arm in r["arms"].items():
            cellsx = "".join(f"{arm['by_stratum'][s]['significant']:>5d}/"
                             f"{arm['by_stratum'][s]['n']:<6d}" for _, _, s in STRATA)
            print(f"  {name:22s}{cellsx}{arm['n_significant']:>8d}")
        for i, stratum_counts in enumerate(r["null"]["by_stratum"]):
            cellsx = "".join(f"{stratum_counts[s]['significant']:>5d}/"
                             f"{stratum_counts[s]['n']:<6d}" for _, _, s in STRATA)
            print(f"  {'frozen null #' + str(i + 1):22s}{cellsx}"
                  f"{r['null']['n_significant'][i]:>8d}")

        paired = r["paired"]
        if paired.get("p_two_sided") is not None:
            a, b = paired["arms"]
            winner = {"a": a, "b": b, None: "neither"}[paired["favours"]]
            print(f"  paired exact test: {a} {paired['a_only']} vs {b} "
                  f"{paired['b_only']} discordant detections, favours {winner}, "
                  f"p = {paired['p_two_sided']:.3g} (two-sided)")
        for name, arm in r["arms"].items():
            print(f"  ER_m vs pooled baseline, {name}: "
                  f"{arm['expansion_rate_pooled_baseline']}")
            if "by_year" in arm:
                split = "   ".join(
                    f"{year}: {v['significant']}/{v['n_problems']} significant, "
                    f"{v['significant_low_base']}/{v['n_low_base']} of the low-base pool"
                    for year, v in arm["by_year"].items())
                print(f"    by exam year — {split}")
        mde = r["minimum_detectable_effect"]
        first = next(iter(mde.values()))
        print(f"  minimum detectable effect: {first['min_endpoint_successes_raw']}/128 "
              f"({first['min_endpoint_rate_raw']:.3f}) at raw alpha against a base of "
              f"zero successes")
        for name, arm in r["arms"].items():
            surviving = [int(p["after"].split("/")[0]) for p in arm["problems"]]
            if surviving:
                print(f"    smallest endpoint count surviving BH in {name}: "
                      f"{min(surviving)}/128")

    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
