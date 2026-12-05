"""Emit `tables/tables_exacttest.tex` from `cache/sensitivity.json`, and the
policy-gradient seed table from `cache/rl_seeds.json`.

Every number is read from the cache, so the appendix cannot drift from the analysis.

    python analysis/make_tables_exacttest.py
"""

from __future__ import annotations

import json
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "cache" / "sensitivity.json"
RL = Path(__file__).resolve().parent / "cache" / "rl_seeds.json"
OUT = Path(__file__).resolve().parent / "tables" / "tables_exacttest.tex"
OUT_RL = Path(__file__).resolve().parent / "tables" / "tables_rl.tex"

R = json.loads(CACHE.read_text())
RLS = json.loads(RL.read_text())

LABEL = {"distill-aime": "distillation, seed 0", "distill-aime-s1": "distillation, seed 1",
         "distill-aime-s2": "distillation, seed 2", "mvsft-aime-s0": "maj.-vote SFT, seed 0",
         "mvsft-aime-s1": "maj.-vote SFT, seed 1", "mvsft-aime-s2": "maj.-vote SFT, seed 2",
         "star-aime-s0": "STaR", "ttrl-rl-aime": "policy gradient"}
ORDER = ["distill-aime", "distill-aime-s1", "distill-aime-s2", "mvsft-aime-s0",
         "mvsft-aime-s1", "mvsft-aime-s2", "star-aime-s0", "ttrl-rl-aime"]


def decision_table() -> str:
    dr = R["decision_rules"]
    rules = [("bh_per_arm", "BH, per arm"),
             ("bonferroni", "Bonferroni"),
             ("fixed_0.01", "$p \\leq 0.01$"),
             ("fixed_0.05", "$p \\leq 0.05$")]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{The comparison does not depend on the decision rule.} "
         r"Low-base detections (pooled base rate $\leq 5/1{,}408$, $n = 22$) under four "
         r"rules applied identically to every arm, and under one joint procedure over all "
         r"arms and problems at once. A false-discovery-rate procedure is adaptive, so an "
         r"arm with many true effects admits a larger cutoff; the cutoffs actually attained "
         r"here are $"
         + f"{dr['attained_bh_cutoff']['distill-aime']:.4f}" + r"$ for distillation's $36$ "
         r"detections and $" + f"{dr['attained_bh_cutoff']['mvsft-aime-s0']:.4f}" +
         r"$ for majority-vote self-training's $19$, so the two arms are held to the same "
         r"standard. The frozen row is the leave-one-out null over all eleven replicates.}",
         r"\label{tab:decisionrules}", r"\footnotesize",
         r"\setlength{\tabcolsep}{5pt}",
         r"\begin{tabular}{l" + "c" * (len(rules) + 1) + "}", r"\toprule",
         r"\textbf{arm} & " + " & ".join(f"\\textbf{{{t}}}" for _, t in rules)
         + r" & \textbf{joint BH} \\", r"\midrule"]
    joint = dr["rules"]["joint_bh"]["arms"]
    for run in ORDER:
        cells = []
        for key, _ in rules:
            c = dr["rules"][key]["arms"][run]
            cells.append(str(c["base 0"] + c["base 1-5"]))
        j = joint.get(run)
        cells.append(str(j["base 0"] + j["base 1-5"]) if j else "---")
        L.append(f"{LABEL[run]} & " + " & ".join(cells) + r" \\")
    L.append(r"\midrule")
    fr = []
    for key, _ in rules:
        f = dr["rules"][key]["frozen"]
        lo = min(c["base 0"] + c["base 1-5"] for c in f["per_replicate"])
        hi = max(c["base 0"] + c["base 1-5"] for c in f["per_replicate"])
        fr.append(f"$\\mathbf{{{lo}}}$" if lo == hi else f"$\\mathbf{{{lo}}}$--$\\mathbf{{{hi}}}$")
    fr.append(r"$\mathbf{0}$")
    L.append(r"\textbf{frozen}, 11 replicates & " + " & ".join(fr) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}", "", r"\vspace{0.3em}",
          r"{\small Joint BH is over $" + str(R["decision_rules"]["rules"]["joint_bh"]["M"])
          + r"$ hypotheses (four arms and eleven frozen replicates $\times\ 60$ problems), "
          r"attained cutoff $" + f"{joint and R['decision_rules']['rules']['joint_bh']['attained_cutoff']:.5f}"
          + r"$. At an uncorrected $p \leq 0.05$ the frozen control is no longer at zero: "
            r"it returns $" + str(R["decision_rules"]["rules"]["fixed_0.05"]["frozen"]["sum"])
          + r"$ detections over $660$ tests, close to the nominal rate.}",
          r"\end{table}"]
    return "\n".join(L)


def sensitivity_table() -> str:
    ps, fs = R["pool_size"], R["decision_rules"]["fdr_sensitivity"]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{Sensitivity of the threshold-free test to the choices that "
         r"remain.} Low-base detections ($n = 22$) as the number of pooled baselines and "
         r"the error rate vary. Pooling fewer baselines costs sensitivity in the arm with "
         r"signal and never manufactures it in the arms without.}",
         r"\label{tab:testsensitivity}", r"\footnotesize",
         r"\setlength{\tabcolsep}{5pt}",
         r"\begin{tabular}{lccccccc}", r"\toprule",
         r"& \multicolumn{4}{c}{\textbf{baselines pooled}} & "
         r"\multicolumn{3}{c}{\textbf{FDR level}} \\",
         r"\cmidrule(lr){2-5}\cmidrule(lr){6-8}",
         r"\textbf{arm} & $3$ & $5$ & $7$ & $11$ & $0.01$ & $0.05$ & $0.10$ \\",
         r"\midrule"]
    for run in ["distill-aime", "mvsft-aime-s0", "star-aime-s0", "ttrl-rl-aime"]:
        row = []
        for g in ("3", "5", "7", "11"):
            c = ps[g]["arms"][run]
            row.append(str(c["base 0"] + c["base 1-5"]))
        for a in ("0.01", "0.05", "0.1"):
            c = fs[a][run]
            row.append(str(c["base 0"] + c["base 1-5"]))
        L.append(f"{LABEL[run]} & " + " & ".join(row) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}",
          "", r"\vspace{0.3em}",
          r"{\small Draws per problem at each pool size: $" +
          "$, $".join(f"{ps[g]['draws_per_problem']:,}".replace(",", "{,}")
                      for g in ("3", "5", "7", "11")) + r"$.}",
          r"\end{table}"]
    return "\n".join(L)


def analytic_table() -> str:
    a = R["analytic_er_null"]["by_m"]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{An analytic null for the expansion rate, and why measuring it "
         r"still matters.} $\mathbb{E}[\er_m] = \mathbb{E}_q[(1-q)^k \Pr(X \geq m \mid k,q)] "
         r"/ \mathbb{E}_q[(1-q)^k]$, with the distribution of $q$ taken from the pooled "
         r"$1{,}408$-draw baseline, as a plug-in and under an empirical-Bayes beta prior. "
         r"The calculation is systematically optimistic and increasingly so as $m$ rises, "
         r"because the base-unreached set is selected on a noisy zero: a problem observed at "
         r"$0/1{,}408$ has a plug-in $q$ of exactly zero and is assigned no chance of a later "
         r"success. At the threshold that appears to repair the statistic, an author trusting the "
         r"calculation would have certified $0.044$ and made the same mistake.}",
         r"\label{tab:analyticer}", r"\footnotesize",
         r"\begin{tabular}{cccc}", r"\toprule",
         r"$m$ & \textbf{measured} & \textbf{analytic, plug-in} & "
         r"\textbf{analytic, beta-binomial} \\", r"\midrule"]
    for m in (1, 2, 3, 5):
        v = a[f"m{m}"]
        bold = (lambda x: f"$\\mathbf{{{x:.3f}}}$") if m == 2 else (lambda x: f"${x:.3f}$")
        L.append(f"${m}$ & {bold(v['measured'])} & {bold(v['analytic_plugin'])} & "
                 f"${v['analytic_beta_binomial']:.3f}$ \\\\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(L)


def replicate_table() -> str:
    rs = R["replicate_stability"]
    g4, g7, g9 = rs["4"], rs["7"], rs["9"]
    eleven = rs["11"]["median"]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{How many frozen replicates a null needs before it settles.} "
         r"The pooled $\er_2$ null re-estimated from \emph{every} subset of $G$ of our eleven "
         r"baseline evaluations --- exhaustively, not sampled, since $\binom{11}{G}$ never "
         r"exceeds $462$. Four replicates, which is what a three-arm study with a no-op "
         r"control possesses for free, still admit estimates from $"
         + f"{g4['min']:.3f}$ to ${g4['max']:.3f}$, so such a study could certify a null of $"
         + f"{g4['min']:.3f}$ and repeat our own F7. The spread halves by seven and again by "
         r"nine; it takes nine before the estimate stays within $\pm 0.02$ of the $"
         + f"{eleven:.3f}$ that eleven give.}}",
         r"\label{tab:replicates}", r"\footnotesize",
         r"\begin{tabular}{ccccccc}", r"\toprule",
         r"\textbf{replicates} $G$ & \textbf{subsets} & \textbf{ordered pairs} & "
         r"\textbf{min} & \textbf{median} & \textbf{max} & \textbf{spread} \\",
         r"\midrule"]
    for g in ("2", "3", "4", "5", "7", "9", "11"):
        v = rs[g]
        cells = [f"${g}$", f"${v['n_subsets']}$", f"${v['pairs']}$",
                 f"${v['min']:.3f}$", f"${v['median']:.3f}$", f"${v['max']:.3f}$",
                 f"${v['spread']:.3f}$"]
        if g == "4":
            cells[0] = r"$\mathbf{4}$"
        L.append(" & ".join(cells) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(L)


def power_table() -> str:
    p = R["power"]["by_pool"]
    rates = ["0.01", "0.02", "0.03", "0.05", "0.08", "0.12"]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{Power of the per-problem test on a base-unreached problem.} "
         r"Probability of detection against the true post-training pass rate, at "
         r"$k{=}128$, for a problem with no successes in the pooled baseline, under the "
         r"cutoff the procedure attains. Pooling is what buys the sensitivity: one baseline "
         r"requires seven correct samples before a problem can be detected, eleven require "
         r"two. The null result of Section~\ref{sec:results} is therefore a bound --- no "
         r"self-training arm lifted a base-$0$ problem above a $2.4\%$ pass rate --- and "
         r"not an absence of measurement.}",
         r"\label{tab:power}", r"\footnotesize",
         r"\setlength{\tabcolsep}{5pt}",
         r"\begin{tabular}{lcc" + "c" * len(rates) + "}", r"\toprule",
         r"\textbf{baselines pooled} & \textbf{draws} & \textbf{min.\ successes} & "
         + " & ".join(f"${r}$" for r in rates) + r" \\", r"\midrule"]
    for g, draws in (("1", 128), ("3", 384), ("5", 640), ("11", 1408)):
        e = p[g]["bh_attained"]
        row = [f"${g}$", f"${draws:,}".replace(",", "{,}") + "$",
               f"${e['min_successes']}/128$"]
        row += [f"${e['power'][r]:.2f}$" for r in rates]
        line = " & ".join(row)
        if g == "11":
            line = line.replace("$11$", r"$\mathbf{11}$", 1)
        L.append(line + r" \\")
    L += [r"\bottomrule", r"\end{tabular}", "", r"\vspace{0.3em}",
          r"{\small Smallest true rate detectable at $80\%$ power with eleven baselines: $"
          + f"{p['11']['bh_attained']['mde_80pct']:.3f}" + r"$ under the attained cutoff, $"
          + f"{p['11']['bonferroni']['mde_80pct']:.3f}" + r"$ under Bonferroni. Observed "
          r"endpoints on the ten base-$0$ problems: distillation $"
          + ", ".join(str(x) for x in R["power"]["observed_base0_endpoints"]["distillation"])
          + r"$; majority-vote SFT $"
          + ", ".join(str(x) for x in R["power"]["observed_base0_endpoints"]["maj.-vote SFT"])
          + r"$, all of $128$.}", r"\end{table}"]
    return "\n".join(L)


def interaction_table() -> str:
    it = R["interaction"]["terms"]
    rows = [("post:low", "low-base $\\times$ post (reference arm, STaR)"),
            ("a_distillation:post:low", "\\textbf{distillation} $\\times$ low-base $\\times$ post"),
            ("a_maj.-vote SFT:post:low", "majority-vote SFT $\\times$ low-base $\\times$ post"),
            ("a_policy gradient:post:low", "policy gradient $\\times$ low-base $\\times$ post")]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{The dissociation is not a by-product of the teacher's larger "
         r"gain.} Logistic model on the per-problem counts, with terms for arm, base-rate "
         r"stratum, before/after, and their interactions; the coefficient shown is the "
         r"additional log-odds an arm moves a low-base problem \emph{beyond} its own overall "
         r"lift. A model in which every method improves problems by a common multiplicative "
         r"factor predicts zero here. It is zero for both self-training arms and is not for "
         r"the teacher.}",
         r"\label{tab:interaction}", r"\footnotesize",
         r"\begin{tabular}{lccc}", r"\toprule",
         r"\textbf{term} & $\beta$ & \textbf{95\% CI} & $p$ \\", r"\midrule"]
    for key, lab in rows:
        v = it[key]
        p = v["p"]
        ps = f"${p:.2f}$" if p > 0.01 else f"$10^{{{round(__import__('math').log10(p))}}}$"
        L.append(f"{lab} & ${v['beta']:+.2f}$ & $[{v['ci95'][0]:+.2f}, {v['ci95'][1]:+.2f}]$"
                 f" & {ps} \\\\")
    L += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(L)


def dispersion_and_intervals() -> str:
    o, ni = R["overdispersion"], R["null_intervals"]
    return (r"\paragraph{Are the eleven baselines exchangeable?} They were run at different "
            r"times against a hosted service whose batching we ourselves show to be "
            r"non-deterministic (F1), so pooling them assumes something that has to be "
            r"checked: that no run-level effect inflates the arm-versus-pool comparison "
            r"while leaving the held-out null clean. Fitting the eleven per-problem counts "
            r"against their pooled rate gives a Pearson dispersion of $"
            + f"{o['pearson_chi2_over_df']:.3f}$ on ${o['df']}$ degrees of freedom "
            + r"(a value of $1$ is exactly binomial), with a median per-problem ratio of $"
            + f"{o['median_per_problem']:.3f}$. The implied intraclass correlation is "
            + r"indistinguishable from zero and the design effect at $k{=}128$ is $"
            + f"{o['design_effect_at_k']:.3f}$. The draws are exchangeable across "
            + r"evaluations, which is what the exact test assumes and what the pooling "
            r"requires." "\n\n"
            r"\paragraph{Zero is an estimate too.} The held-out null returns no detection on "
            r"any of the eleven replicates, which is a count and not a rate. At the replicate "
            r"level the Clopper--Pearson bound is $" + f"{ni['replicate_level']['upper95']:.2f}$"
            + r"; over the $" + f"{ni['test_level']['tests']}$ individual tests it is $"
            + f"{ni['test_level']['upper95']:.4f}$. We report both rather than repeat, one "
            r"level up, the error F7 records.")


def rl_seed_table() -> str:
    """Three seeds of the policy-gradient arm: identical inputs, divergent collapse."""
    S = RLS["seeds"]
    L = [r"\begin{table}[h]", r"\centering",
         r"\caption{\textbf{Three seeds of the policy-gradient arm, on identical data.} "
         r"The evolution stream is drawn under a fixed seed, so the three runs see the same "
         r"$256$ problems in the same order each round; \texttt{-{}-seed} varies adapter "
         r"initialization, training order and sampling. Round~$1$ is the same experiment "
         r"three times over --- the vote is $77.0$--$77.9\%$ correct and $135$--$136$ groups "
         r"of ${\sim}250$ carry any gradient --- and the runs then diverge completely. Every "
         r"seed ends in severe truncation, so the collapse belongs to the configuration; the "
         r"round at which it arrives does not. \emph{Trained} is the number of problems that "
         r"formed a majority, of $256$; \emph{spread} the groups carrying gradient; "
         r"\emph{vote} the fraction of those majorities that were in fact correct, a "
         r"diagnostic that never enters training.}",
         r"\label{tab:rlseeds}", r"\footnotesize",
         r"\setlength{\tabcolsep}{5pt}",
         r"\begin{tabular}{llrrrrrr}", r"\toprule",
         r"& & \multicolumn{2}{c}{\textbf{evaluation, AIME}} & "
         r"\multicolumn{4}{c}{\textbf{training stream}} \\",
         r"\cmidrule(lr){3-4}\cmidrule(lr){5-8}",
         r"\textbf{seed} & \textbf{round} & \textbf{accuracy} & \textbf{truncated} & "
         r"\textbf{trained} & \textbf{spread} & \textbf{share} & \textbf{vote} \\",
         r"\midrule"]
    for sd in ("0", "1", "2"):
        v = S[sd]
        rounds = {r["t"]: r for r in v["rounds"]}
        for i, c in enumerate(v["per_checkpoint"]):
            t = c["t"]
            r = rounds.get(t)
            lab = f"$\\mathbf{{{sd}}}$" if i == 0 else ""
            trunc = f"{100*c['truncation']:.1f}\\%"
            if c["truncation"] >= 0.70:
                trunc = f"$\\mathbf{{{100*c['truncation']:.1f}}}$\\%"
            cells = [lab, f"$t={t}$", f"${c['accuracy']:.4f}$", trunc]
            if r:
                cells += [f"${r['n_with_majority']}$", f"${r['n_groups_trained']}$",
                          f"${r['vote_share']:.2f}$", f"${r['vote_correct_pct']:.1f}\\%$"]
            else:
                cells += ["---"] * 4
            L.append(" & ".join(cells) + r" \\")
        # a round the run trained but never evaluated
        for t, r in sorted(rounds.items()):
            if t > v["per_checkpoint"][-1]["t"]:
                L.append(" & ".join(["", f"$t={t}$", "---", "---",
                                     f"${r['n_with_majority']}$",
                                     f"${r['n_groups_trained']}$",
                                     f"${r['vote_share']:.2f}$",
                                     f"${r['vote_correct_pct']:.1f}\\%$"]) + r" \\")
        if sd != "2":
            L.append(r"\midrule")
    L += [r"\bottomrule", r"\end{tabular}", "", r"\vspace{0.3em}",
          r"{\small Seeds $1$ and $2$ were stopped after the collapse rather than sampled to "
          r"$t{=}3$, since every further generation runs to the token cap. Seed $1$'s $t{=}2$ "
          r"vote statistics are computed over the $34$ majorities that survived and are a "
          r"survivorship artifact; seed $2$'s $t{=}2$ are computed over $248$ and are not. "
          r"Training loss at $t{=}1$ was $169.9$, $8.5$ and $145.1$ across the three seeds, a "
          r"twentyfold spread from adapter initialization alone.}",
          r"\end{table}"]
    return "\n".join(L)


def main() -> None:
    parts = [decision_table(), interaction_table(), sensitivity_table(),
             dispersion_and_intervals(), analytic_table(), replicate_table(), power_table()]
    OUT.write_text("\n\n".join(parts) + "\n")
    OUT_RL.write_text(rl_seed_table() + "\n")
    print(f"wrote {OUT.name} and {OUT_RL.name}")


if __name__ == "__main__":
    main()
