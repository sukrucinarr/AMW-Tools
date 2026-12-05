"""Sensitivity of the audit's conclusions to the analysis choices that remain.

Four objections can be raised against the corrected audit, and all four are checkable
against records we already hold. Nothing here needs a new experiment.

  1. BH-FDR adaptivity. Detection counts under BH are said not to be comparable across arms
     with different global signal density, because BH raises an arm's effective cutoff in
     proportion to how many true effects it contains. That is true of BH's *permissible*
     cutoff k*alpha/M; it is not true of its *attained* cutoff, which is the k-th smallest
     p-value. We report both, and repeat the whole comparison under Bonferroni, under a
     joint BH across arms x problems, and at fixed thresholds.

  2. The dissociation confounded with improvement magnitude. Fit the arm x stratum x post
     interaction on the raw per-problem counts.

  3. Expansion proper. Report base-0 (n=10) separately from base-1--5 (n=12), with exact
     tests, and the power the test has on that population.

  4. Run-level batch effects. Estimate over-dispersion across the eleven AIME baselines.

  Also: the analytic ER_m null that appears to be derivable in closed form (it is, and it
  does not reproduce the measured one); the number of frozen replicates needed before a
  null stabilises; and quantile alternatives to the two sample maxima the paper uses as
  gates.

    python analysis/sensitivity.py

Writes `cache/sensitivity.json`.
"""

from __future__ import annotations

import itertools
import json
import random
from math import comb
from pathlib import Path

import numpy as np
from scipy.stats import betabinom, binom

from audit import axes_of, cells, ledger

CACHE = Path(__file__).resolve().parent / "cache"
OUT = CACHE / "sensitivity.json"
K = 128
FDR = 0.05
M_AIME = 60

LADDER = {
    "maj.-vote SFT": ["mvsft-aime-s0", "mvsft-aime-s1", "mvsft-aime-s2"],
    "STaR": ["star-aime-s0"],
    "distillation": ["distill-aime", "distill-aime-s1", "distill-aime-s2"],
    "policy gradient": ["ttrl-rl-aime"],
}
SELF_TRAINING = ("maj.-vote SFT", "STaR", "policy gradient")


# --------------------------------------------------------------------------- primitives


def fisher_one_sided(a: int, b: int, c: int, d: int) -> float:
    """P(row-1 successes >= a) under the hypergeometric null for [[a, b], [c, d]]."""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if n == 0 or c1 == 0:
        return 1.0
    total = comb(n, c1)
    return sum(comb(r1, x) * comb(r2, c1 - x) / total
               for x in range(a, min(r1, c1) + 1))


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if n == 0 or c1 == 0:
        return 1.0
    total = comb(n, c1)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    probs = [comb(r1, x) * comb(r2, c1 - x) / total for x in range(lo, hi + 1)]
    return sum(p for p in probs if p <= probs[a - lo] * (1 + 1e-9))


def bh(pvals: dict, alpha: float = FDR):
    """Benjamini-Hochberg. Returns (detected set, attained cutoff)."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    k = 0
    for i, (_, v) in enumerate(items, 1):
        if v <= i * alpha / len(items):
            k = i
    return {x[0] for x in items[:k]}, (items[k - 1][1] if k else 0.0)


def pooled(evals) -> dict:
    tot: dict = {}
    for e in evals:
        run, t = e.split("@t")
        d = cells(run)
        for p in axes_of(run)[0]:
            n, c = d[(int(t), p)][0], d[(int(t), p)][1]
            slot = tot.setdefault(p, [0, 0])
            slot[0] += n
            slot[1] += c
    return tot


def endpoint(run: str) -> dict:
    d = cells(run)
    problems, checkpoints = axes_of(run)
    t = checkpoints[-1]
    return {p: (d[(t, p)][0], d[(t, p)][1]) for p in problems}


# --------------------------------------------------------------------------- setup

BASE = json.loads((CACHE / "nulls.json").read_text())["aime"]["base_evaluations"]
POOL = pooled(BASE)
PROBS = sorted(POOL)
STRATUM = {p: ("base 0" if POOL[p][1] == 0 else
               "base 1-5" if POOL[p][1] <= 5 else "base >5") for p in PROBS}
BASE0 = [p for p in PROBS if STRATUM[p] == "base 0"]
BASE15 = [p for p in PROBS if STRATUM[p] == "base 1-5"]
LOWBASE = BASE0 + BASE15


def pvalues(counts: dict, pool: dict = POOL) -> dict:
    return {p: fisher_one_sided(counts[p][1], counts[p][0] - counts[p][1],
                                pool[p][1], pool[p][0] - pool[p][1]) for p in PROBS}


ARM_P = {r: pvalues(endpoint(r)) for runs in LADDER.values() for r in runs}
FROZEN_P = {}
for e in BASE:
    run, t = e.split("@t")
    d = cells(run)
    held = {p: (d[(int(t), p)][0], d[(int(t), p)][1]) for p in axes_of(run)[0]}
    FROZEN_P[e] = pvalues(held, pooled([x for x in BASE if x != e]))


def split(det) -> dict:
    return {"base 0": sum(1 for p in det if STRATUM[p] == "base 0"),
            "base 1-5": sum(1 for p in det if STRATUM[p] == "base 1-5"),
            "base >5": sum(1 for p in det if STRATUM[p] == "base >5"),
            "total": len(det)}


# --------------------------------------------------------------------------- analyses


def decision_rules() -> dict:
    """The comparison under BH, Bonferroni, joint BH, and fixed thresholds."""
    out = {"attained_bh_cutoff": {}, "rules": {}}
    for r, pv in ARM_P.items():
        out["attained_bh_cutoff"][r] = bh(pv)[1]

    def record(name, per_arm, frozen_counts):
        out["rules"][name] = {"arms": per_arm,
                              "frozen": {"per_replicate": frozen_counts,
                                         "min": min(c["total"] for c in frozen_counts),
                                         "max": max(c["total"] for c in frozen_counts),
                                         "sum": sum(c["total"] for c in frozen_counts),
                                         "low_base_sum": sum(c["base 0"] + c["base 1-5"]
                                                             for c in frozen_counts)}}

    record("bh_per_arm",
           {r: split(bh(pv)[0]) for r, pv in ARM_P.items()},
           [split(bh(pv)[0]) for pv in FROZEN_P.values()])
    bonf = FDR / M_AIME
    record("bonferroni",
           {r: split({p for p, v in pv.items() if v <= bonf}) for r, pv in ARM_P.items()},
           [split({p for p, v in pv.items() if v <= bonf}) for pv in FROZEN_P.values()])
    for thr in (0.01, 0.05):
        record(f"fixed_{thr}",
               {r: split({p for p, v in pv.items() if v <= thr}) for r, pv in ARM_P.items()},
               [split({p for p, v in pv.items() if v <= thr}) for pv in FROZEN_P.values()])

    # joint BH over (arm, problem), seed 0 of each arm plus all eleven frozen replicates
    seed0 = ["mvsft-aime-s0", "star-aime-s0", "distill-aime", "ttrl-rl-aime"]
    joint = {(r, p): v for r in seed0 for p, v in ARM_P[r].items()}
    joint.update({("frozen:" + e, p): v for e, pv in FROZEN_P.items() for p, v in pv.items()})
    det, cut = bh(joint)
    out["rules"]["joint_bh"] = {
        "M": len(joint), "attained_cutoff": cut,
        "arms": {r: split({p for (a, p) in det if a == r}) for r in seed0},
        "frozen": {"total": sum(1 for (a, _) in det if a.startswith("frozen"))}}
    out["fdr_sensitivity"] = {
        str(alpha): {r: split(bh(pv, alpha)[0]) for r, pv in ARM_P.items()}
        for alpha in (0.01, 0.05, 0.10)}
    return out


def pool_size_sensitivity() -> dict:
    """Detections when 3, 5, 7 or 11 baselines are pooled (first G, fixed order)."""
    out = {}
    for g in (3, 5, 7, 11):
        pl = pooled(BASE[:g])
        arms = {}
        for r in ("mvsft-aime-s0", "star-aime-s0", "distill-aime", "ttrl-rl-aime"):
            arms[r] = split(bh(pvalues(endpoint(r), pl))[0])
        out[str(g)] = {"draws_per_problem": list(pl.values())[0][0], "arms": arms}
    return out


def expansion_proper() -> dict:
    """base-0 and base-1--5 reported separately, per seed and pooled over seeds."""
    per_seed = {r: {"base 0": sum(1 for p in bh(ARM_P[r])[0] if p in BASE0),
                    "base 1-5": sum(1 for p in bh(ARM_P[r])[0] if p in BASE15)}
                for r in ARM_P}
    union = {arm: set().union(*[bh(ARM_P[r])[0] for r in runs])
             for arm, runs in LADDER.items()}
    selftrain = set().union(*[union[a] for a in SELF_TRAINING])
    out = {"n_base0": len(BASE0), "n_base15": len(BASE15), "per_seed": per_seed,
           "union": {}}
    for name, pop in (("base0", BASE0), ("low_base", LOWBASE),
                      ("base0_2026", [p for p in BASE0 if "2026" in p]),
                      ("low_base_2026", [p for p in LOWBASE if "2026" in p])):
        d = len(union["distillation"] & set(pop))
        s = len(selftrain & set(pop))
        out["union"][name] = {"n": len(pop), "distillation": d, "self_training": s,
                              "fisher_two_sided": fisher_two_sided(d, len(pop) - d,
                                                                   s, len(pop) - s)}
    return out


def seed_stratified() -> dict:
    """An exact test stratified by seed, replacing the union-over-seeds pooling.

    Under the null of no arm difference, each seed contributes an independent 2x2 table on
    the same problem population; we combine the per-seed one-sided p-values by Fisher's
    method rather than pooling detections, which is a max-statistic over seeds.
    """
    from math import log
    from scipy.stats import chi2
    out = {}
    dist_runs = LADDER["distillation"]
    for arm in SELF_TRAINING:
        runs = LADDER[arm]
        per = []
        for i, r in enumerate(runs):
            dr = dist_runs[min(i, len(dist_runs) - 1)]
            d = sum(1 for p in bh(ARM_P[dr])[0] if p in LOWBASE)
            s = sum(1 for p in bh(ARM_P[r])[0] if p in LOWBASE)
            n = len(LOWBASE)
            per.append({"seed": i, "distillation": d, arm: s,
                        "p_one_sided": fisher_one_sided(d, n - d, s, n - s)})
        stat = -2 * sum(log(max(x["p_one_sided"], 1e-300)) for x in per)
        out[arm] = {"per_seed": per, "fisher_combined_chi2": stat,
                    "df": 2 * len(per),
                    "p_combined": float(chi2.sf(stat, 2 * len(per)))}
    return out


def interaction() -> dict:
    """arm x stratum x post logistic interaction on the raw per-problem counts."""
    import pandas as pd
    import statsmodels.api as sm
    sel = {"distillation": "distill-aime", "maj.-vote SFT": "mvsft-aime-s0",
           "STaR": "star-aime-s0", "policy gradient": "ttrl-rl-aime"}
    rows = []
    for arm, r in sel.items():
        end = endpoint(r)
        for p in PROBS:
            bn, bc = POOL[p]
            an, ac = end[p]
            low = int(STRATUM[p] != "base >5")
            rows.append((arm, low, 1, ac, an - ac))
            rows.append((arm, low, 0, bc, bn - bc))
    df = pd.DataFrame(rows, columns=["arm", "low", "post", "succ", "fail"])
    df = df[(df.succ + df.fail) > 0]
    X = pd.get_dummies(df["arm"], prefix="a", drop_first=True).astype(float)
    X["post"], X["low"] = df["post"].values, df["low"].values
    for c in [c for c in X.columns if c.startswith("a_")]:
        X[f"{c}:post"] = X[c] * X["post"]
    X["post:low"] = X["post"] * X["low"]
    for c in [c for c in X.columns if c.startswith("a_") and ":" not in c]:
        X[f"{c}:post:low"] = X[c] * X["post"] * X["low"]
    X = sm.add_constant(X)
    y = np.column_stack([df["succ"].values, df["fail"].values]).astype(float)
    fit = sm.GLM(y, X.values, family=sm.families.Binomial()).fit()
    terms = {}
    for name, co, se, pv in zip(X.columns, fit.params, fit.bse, fit.pvalues):
        if name.endswith(":post:low") or name == "post:low":
            terms[name] = {"beta": float(co), "se": float(se), "p": float(pv),
                           "ci95": [float(co - 1.96 * se), float(co + 1.96 * se)]}
    return {"reference_arm": "STaR", "terms": terms}


def overdispersion() -> dict:
    """Pearson dispersion of the eleven AIME baselines about their pooled rate."""
    per = {p: [] for p in PROBS}
    for e in BASE:
        run, t = e.split("@t")
        d = cells(run)
        for p in PROBS:
            per[p].append((d[(int(t), p)][0], d[(int(t), p)][1]))
    chi = 0.0
    dof = 0
    ratios = []
    for p in PROBS:
        ns = [x[0] for x in per[p]]
        cs = [x[1] for x in per[p]]
        n, c = sum(ns), sum(cs)
        if c == 0 or c == n:
            continue
        q = c / n
        stat = sum((ci - ni * q) ** 2 / (ni * q * (1 - q)) for ni, ci in zip(ns, cs))
        chi += stat
        dof += len(ns) - 1
        ratios.append(stat / (len(ns) - 1))
    ratio = chi / dof
    rho = (ratio - 1) / (K - 1)
    return {"pearson_chi2_over_df": ratio, "df": dof, "n_problems": len(ratios),
            "median_per_problem": float(np.median(ratios)),
            "max_per_problem": float(max(ratios)),
            "implied_icc": rho, "design_effect_at_k": 1 + (K - 1) * max(rho, 0.0)}


def analytic_er_null() -> dict:
    """E[ER_m] under a binomial model with the q-distribution from the pooled draws."""
    measured = json.loads((CACHE / "nulls.json").read_text())["aime"]["expansion"]
    q = np.array([POOL[p][1] / POOL[p][0] for p in PROBS])
    mean, var = q.mean(), q.var()
    s = max(mean * (1 - mean) / var - 1, 1e-6)
    a0, b0 = mean * s, (1 - mean) * s
    out = {"beta_prior": {"alpha": float(a0), "beta": float(b0)}, "by_m": {}}
    for m in (1, 2, 3, 5):
        num = float(np.sum((1 - q) ** K * (1 - binom.cdf(m - 1, K, q))))
        den = float(np.sum((1 - q) ** K))
        num_eb = den_eb = 0.0
        for p in PROBS:
            n0, c0 = POOL[p]
            a, b = a0 + c0, b0 + n0 - c0
            p_none = float(betabinom.pmf(0, K, a, b))
            num_eb += p_none * float(1 - betabinom.cdf(m - 1, K, a, b))
            den_eb += p_none
        out["by_m"][f"m{m}"] = {"measured": measured[f"m{m}"]["pooled_rate"],
                                "analytic_plugin": num / den,
                                "analytic_beta_binomial": num_eb / den_eb}
    return out


def replicate_stability(m: int = 2) -> dict:
    """The pooled ER_m null estimated from every subset of G baselines."""
    def er(evals):
        hit = tot = 0
        for e1, e2 in itertools.permutations(evals, 2):
            r1, t1 = e1.split("@t")
            r2, t2 = e2.split("@t")
            d1, d2 = cells(r1), cells(r2)
            unreached = [p for p in PROBS if d1[(int(t1), p)][1] == 0]
            hit += sum(1 for p in unreached if d2[(int(t2), p)][1] >= m)
            tot += len(unreached)
        return hit / tot if tot else float("nan")

    # Every subset, not a sample of them: C(11,g) never exceeds 462, so the estimate
    # below is exact rather than itself a draw. An earlier version sampled 60 subsets and
    # the reported spread moved with the sampling seed, which is the paper's own F7.
    out = {}
    for g in (2, 3, 4, 5, 7, 9, 11):
        subsets = list(itertools.combinations(BASE, g))
        rates = [er(list(s)) for s in subsets]
        out[str(g)] = {"pairs": g * (g - 1), "n_subsets": len(subsets),
                       "min": min(rates), "median": float(np.median(rates)),
                       "max": max(rates), "spread": max(rates) - min(rates)}
    return out


def envelope_quantiles() -> dict:
    """The frozen solve-rate envelope as a quantile rather than a sample maximum."""
    evb = json.loads((CACHE / "nulls.json").read_text())["band"]["base_evaluations"]
    pi = {}
    for e in evb:
        r, t = e.split("@t")
        d = cells(r)
        pi[e] = {p: d[(int(t), p)][1] / d[(int(t), p)][0] for (tt, p) in d if tt == int(t)}
    per_pair = []
    for e1, e2 in itertools.permutations(evb, 2):
        common = sorted(set(pi[e1]) & set(pi[e2]))
        per_pair.append(np.array([abs(pi[e2][p] - pi[e1][p]) for p in common]))
    allv = np.concatenate(per_pair)
    gates = {"max_over_pairs": float(max(a.max() for a in per_pair)),
             "q999": float(np.quantile(allv, 0.999)),
             "q995": float(np.quantile(allv, 0.995)),
             "q99": float(np.quantile(allv, 0.99))}
    survive = {}
    for name, run in (("STaR", "star-hbl"), ("maj.-vote SFT", "ttrl-hbl")):
        _, corrupted, pi_arm, _, ck = ledger(run)
        drops = np.array([pi_arm[(ck[0], p)] - pi_arm[(ck[-1], p)] for p in corrupted])
        survive[name] = {"n": int(len(drops)),
                         **{g: int((drops > v).sum()) for g, v in gates.items()}}
    return {"n_pairs": len(per_pair), "gates": gates, "survivors": survive}


def power_surface() -> dict:
    """Detection probability against a true post-training rate, by pool size and cutoff."""
    out = {"by_pool": {}}
    for pool_n, label in ((1408, "11"), (640, "5"), (384, "3"), (128, "1")):
        entry = {}
        for cutoff, cl in ((0.0095, "bh_attained"), (FDR / M_AIME, "bonferroni")):
            need = 0
            while need <= K and fisher_one_sided(need, K - need, 0, pool_n) > cutoff:
                need += 1
            curve = {f"{pi:.2f}": float(1 - binom.cdf(need - 1, K, pi))
                     for pi in (0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.20)}
            mde = next((float(pi) for pi in np.arange(0.005, 0.5, 0.001)
                        if 1 - binom.cdf(need - 1, K, pi) >= 0.80), None)
            entry[cl] = {"min_successes": need, "power": curve, "mde_80pct": mde}
        out["by_pool"][label] = entry
    out["observed_base0_endpoints"] = {
        "distillation": sorted(endpoint("distill-aime")[p][1] for p in BASE0),
        "maj.-vote SFT": sorted(endpoint("mvsft-aime-s0")[p][1] for p in BASE0)}
    return out


def null_intervals() -> dict:
    """Clopper-Pearson upper bounds for the two zeros the paper reports."""
    def cp_upper(k, n, alpha=0.05):
        from scipy.stats import beta
        return 1.0 if k == n else float(beta.ppf(1 - alpha, k + 1, n - k))
    return {"replicate_level": {"detections": 0, "replicates": len(BASE),
                                "upper95": cp_upper(0, len(BASE))},
            "test_level": {"detections": 0, "tests": len(BASE) * len(PROBS),
                           "upper95": cp_upper(0, len(BASE) * len(PROBS))}}


def ladder_expansion_rates() -> dict:
    """ER_m on the matched ladder arms, so F2 no longer rests on the superseded arm."""
    out = {}
    for arm, runs in LADDER.items():
        out[arm] = []
        for r in runs:
            d = cells(r)
            problems, ck = axes_of(r)
            unreached = [p for p in problems if d[(0, p)][1] == 0]
            row = {"run": r, "n_unreached": len(unreached)}
            for m in (1, 2, 3, 5):
                row[f"m{m}"] = sum(1 for p in unreached if d[(ck[-1], p)][1] >= m)
            out[arm].append(row)
    return out


def truncation_aime() -> dict:
    from audit import truncation_by_checkpoint
    return {r: [round(100 * v, 1) for _, v in sorted(truncation_by_checkpoint(r).items())]
            for r in ("distill-aime", "distill-aime-s1", "distill-aime-s2",
                      "mvsft-aime-s0", "star-aime-s0", "ttrl-rl-aime")}


def symmetric_baseline_floor() -> dict:
    """The band floor when the baseline state is set by the band rather than by 1/2.

    Equation 3 has no previous state at t=0, so the paper assigns s_0 by a bare threshold
    at 1/2 and notes that this leaves problems inside the band unprotected at that one
    checkpoint. The symmetric alternative is to drop them: a problem whose baseline falls
    inside the band has no determinate initial state and cannot transition.
    """
    import math
    hi, lo = 0.5 + 2 * math.sqrt(1 / (4 * K)), 0.5 - 2 * math.sqrt(1 / (4 * K))
    out = {}
    for name, run in (("frozen floor", "noop-tinker-hardband-l-Qwen3-8B-n1163k128"),
                      ("STaR", "star-hbl"), ("maj.-vote SFT", "ttrl-hbl")):
        d = cells(run)
        problems, ck = axes_of(run)
        learned = corrupted = indeterminate = 0
        for p in problems:
            seq = [d[(t, p)][1] / d[(t, p)][0] for t in ck if d.get((t, p))]
            if lo <= seq[0] < hi:
                indeterminate += 1
                continue
            state = first = "S" if seq[0] >= hi else "U"
            for v in seq[1:]:
                state = "S" if v >= hi else ("U" if v < lo else state)
            learned += first == "U" and state == "S"
            corrupted += first == "S" and state == "U"
        out[name] = {"learned": learned, "corrupted": corrupted,
                     "indeterminate": indeterminate, "n": len(problems)}
    return out


def main() -> None:
    report = {
        "decision_rules": decision_rules(),
        "pool_size": pool_size_sensitivity(),
        "expansion_proper": expansion_proper(),
        "seed_stratified": seed_stratified(),
        "interaction": interaction(),
        "overdispersion": overdispersion(),
        "analytic_er_null": analytic_er_null(),
        "replicate_stability": replicate_stability(),
        "envelope_quantiles": envelope_quantiles(),
        "power": power_surface(),
        "null_intervals": null_intervals(),
        "ladder_expansion": ladder_expansion_rates(),
        "truncation_aime": truncation_aime(),
        "symmetric_baseline": symmetric_baseline_floor(),
    }
    OUT.write_text(json.dumps(report, indent=1))
    print(f"wrote {OUT.name}")
    dr = report["decision_rules"]
    print("  attained BH cutoffs:", {k: round(v, 5) for k, v in
                                     dr["attained_bh_cutoff"].items()})
    print("  over-dispersion chi2/df:", round(report["overdispersion"]
                                              ["pearson_chi2_over_df"], 3))
    print("  interaction (distillation x low-base):",
          report["interaction"]["terms"].get("a_distillation:post:low"))


if __name__ == "__main__":
    main()
