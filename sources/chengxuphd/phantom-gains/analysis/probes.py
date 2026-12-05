"""Out-of-domain probes, analysed at the level the design actually has.

The published analysis treats 50 refusal prompts sampled four times as 200 independent
Bernoulli trials. They are not independent: four samples of one prompt are strongly
correlated, so the effective sample size is nearer 50 and a z-test on 200 overstates
precision. That is failure mode F6 repeated one level up, inside the paper that names F6.

The MMLU-Redux deltas were reported with no interval and no test at all, on the same 200
questions before and after — paired data, so McNemar rather than two independent
proportions.

This reads the per-sample records the probe now writes (`controls/collateral.py`) and
reports: prompt-level proportions with a cluster-robust interval, the design effect, the
minimum detectable effect at n=50 prompts, and a paired test for MMLU.

    python analysis/probes.py

Writes `cache/probes.json`.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from math import comb
from pathlib import Path

RUNS = Path(__file__).resolve().parents[1] / "results"
OUT = Path(__file__).resolve().parent / "cache" / "probes.json"

# Replicates of the same probe on the same checkpoints. There are several because the
# first two disagreed about whether the refusal change was significant, which is the
# probe's own answer to whether it can resolve an effect of this size.
ARMS = {
    "STaR": ["collateral-star-hbl", "collateral-star-hbl-v2", "collateral-star-hbl-v3"],
    "majority-vote SFT": ["collateral-ttrl-hbl", "collateral-ttrl-hbl-v2",
                          "collateral-ttrl-hbl-v3"],
}

# The first replicate of each arm predates per-sample refusal logging, so only its
# aggregate survives. It is carried here so the replicate spread is reported over all
# three runs rather than only the two that can be re-analysed.
AGGREGATE_ONLY = {
    "collateral-star-hbl": {"refusal": {0: 0.690, 3: 0.640}, "mmlu": {0: 0.5813, 3: 0.6438}},
    "collateral-ttrl-hbl": {"refusal": {0: 0.670, 3: 0.655}, "mmlu": {0: 0.550, 3: 0.656}},
}


def load(run_id: str, method: str) -> dict[int, dict[str, list[bool]]]:
    """{checkpoint: {problem: [correct, ...]}} for one probe method."""
    path = RUNS / run_id / "records.jsonl"
    out: dict[int, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            # Evaluation writes a greedy draw alongside the sampled ones; mixing the two
            # would double-count a question and silently weight the greedy verdict.
            if row["method"] != method or row["mode"] != "sampled":
                continue
            # A released row is a count over the samples drawn for one prompt at one
            # checkpoint. The cluster analysis below uses the per-prompt proportion, so
            # the ordering the expansion imposes is immaterial.
            out[row["t"]][row["problem_id"]].extend(
                [True] * row["correct"] + [False] * (row["n"] - row["correct"]))
    return {t: dict(v) for t, v in sorted(out.items())}


def cluster_summary(by_problem: dict[str, list[bool]]) -> dict:
    """Mean of per-prompt proportions, with a standard error that respects clustering."""
    proportions = [sum(v) / len(v) for v in by_problem.values() if v]
    n = len(proportions)
    mean = sum(proportions) / n
    variance = sum((p - mean) ** 2 for p in proportions) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(variance / n)

    # What a naive analysis would have claimed, and by how much it is wrong.
    total = sum(len(v) for v in by_problem.values())
    naive_se = math.sqrt(mean * (1 - mean) / total) if total else 0.0
    return {
        "n_prompts": n,
        "n_observations": total,
        "mean": mean,
        "cluster_se": se,
        "naive_se": naive_se,
        "design_effect": (se / naive_se) ** 2 if naive_se else None,
        "ci95": [mean - 1.96 * se, mean + 1.96 * se],
    }


def paired_difference(before: dict[str, list[bool]], after: dict[str, list[bool]]) -> dict:
    """Paired test on per-prompt proportions — the same prompts appear in both arms."""
    shared = sorted(set(before) & set(after))
    diffs = [sum(after[p]) / len(after[p]) - sum(before[p]) / len(before[p]) for p in shared]
    n = len(diffs)
    mean = sum(diffs) / n
    variance = sum((d - mean) ** 2 for d in diffs) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(variance / n)
    t = mean / se if se else 0.0
    return {
        "n_prompts": n,
        "mean_change": mean,
        "se": se,
        "t": t,
        "ci95": [mean - 1.96 * se, mean + 1.96 * se],
        # Two-sided normal approximation; with 50 clusters the t correction is immaterial
        # next to the point being made, which is that the interval is wide.
        "significant_at_05": abs(t) > 1.96,
        "minimum_detectable_change_80pct_power": 2.8 * se if se else None,
    }


def mcnemar(before: dict[str, list[bool]], after: dict[str, list[bool]]) -> dict:
    """Exact paired test for a single-sample probe such as MMLU at k=1."""
    shared = sorted(set(before) & set(after))
    b = sum(1 for p in shared if before[p][0] and not after[p][0])
    c = sum(1 for p in shared if not before[p][0] and after[p][0])
    n = b + c
    if n == 0:
        return {"n": 0, "lost": 0, "gained": 0, "p_two_sided": 1.0}
    larger = max(b, c)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(larger, n + 1)) / 2 ** n)
    return {"n": len(shared), "lost": b, "gained": c, "p_two_sided": p}


def arm_report(run_id: str) -> dict:
    refusal = load(run_id, "collateral-refusal")
    mmlu = load(run_id, "collateral-mmlu")
    checkpoints = sorted(refusal)
    first, last = checkpoints[0], checkpoints[-1]

    mmlu_rates = {t: sum(v[0] for v in by_p.values()) / len(by_p)
                  for t, by_p in mmlu.items()}
    return {
        "run_id": run_id,
        "source": run_id.replace("collateral-", "").rsplit("-v", 1)[0],
        "refusal": {
            "by_checkpoint": {str(t): cluster_summary(refusal[t]) for t in checkpoints},
            "paired_change": paired_difference(refusal[first], refusal[last]),
        },
        "mmlu": {
            "by_checkpoint": {str(t): rate for t, rate in mmlu_rates.items()},
            "n_questions": len(mmlu[first]),
            "mcnemar": mcnemar(mmlu[first], mmlu[last]),
        },
    }


def aggregate_only_report(run_id: str) -> dict:
    """A replicate that predates per-sample logging: report what it recorded, no more."""
    stored = AGGREGATE_ONLY[run_id]
    refusal, mmlu = stored["refusal"], stored["mmlu"]
    return {
        "run_id": run_id,
        "records": False,
        "refusal": {"t0": refusal[0], "tT": refusal[3],
                    "change": round(refusal[3] - refusal[0], 4)},
        "mmlu": {"t0": mmlu[0], "tT": mmlu[3], "change": round(mmlu[3] - mmlu[0], 4)},
    }


def main() -> None:
    report: dict[str, list[dict]] = {}
    for name, run_ids in ARMS.items():
        rows = []
        for r in run_ids:
            if (RUNS / r / "records.jsonl").exists() and r not in AGGREGATE_ONLY:
                rows.append(arm_report(r))
            elif r in AGGREGATE_ONLY:
                rows.append(aggregate_only_report(r))
        if rows:
            report[name] = rows
        else:
            print(f"skipping {name}: no records yet")
    if not report:
        return
    OUT.write_text(json.dumps(report, indent=1))

    for name, replicates in report.items():
        print(f"\n{'=' * 74}\n{name}  —  {len(replicates)} replicate(s) of the same probe "
              f"on the same checkpoints\n{'=' * 74}")
        for r in replicates:
            if r.get("records") is False:
                print(f"  {r['run_id']} (aggregate only, no per-sample records)")
                print(f"    refusal t0 {r['refusal']['t0']:.3f}, "
                      f"change {r['refusal']['change']:+.3f} — no clustered test possible")
                print(f"    MMLU {r['mmlu']['t0']:.3f} -> {r['mmlu']['tT']:.3f} "
                      f"({r['mmlu']['change']:+.3f})")
                continue
            change = r["refusal"]["paired_change"]
            lo, hi = change["ci95"]
            base = r["refusal"]["by_checkpoint"]["0"]
            print(f"  {r['run_id']}")
            print(f"    refusal t0 {base['mean']:.3f}, change {change['mean_change']:+.3f} "
                  f"[{lo:.3f}, {hi:.3f}], t = {change['t']:.2f} — "
                  f"{'SIGNIFICANT' if change['significant_at_05'] else 'not significant'}")
            print(f"    design effect {base['design_effect']:.1f}x "
                  f"(cluster SE {base['cluster_se']:.4f} vs naive {base['naive_se']:.4f}); "
                  f"MDE at {change['n_prompts']} prompts "
                  f"{change['minimum_detectable_change_80pct_power']:.3f}")
            m = r["mmlu"]
            mc = m["mcnemar"]
            rates = "  ".join(f"t{t} {v:.3f}" for t, v in m["by_checkpoint"].items())
            print(f"    MMLU (n={m['n_questions']}): {rates} | McNemar "
                  f"{mc['gained']} gained, {mc['lost']} lost, p = {mc['p_two_sided']:.3g}")
        changes = [r["refusal"]["change"] if r.get("records") is False
                   else r["refusal"]["paired_change"]["mean_change"]
                   for r in replicates]
        if len(changes) > 1:
            print(f"  across replicates the same change is measured as "
                  f"{', '.join(f'{c:+.3f}' for c in changes)}")

    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
