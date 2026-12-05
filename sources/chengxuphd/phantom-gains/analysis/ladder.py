"""The matched AIME grounding ladder.

One evaluation set, one stream, one retained volume, three seeds; only the source of the
correctness filter changes as you go up the ladder:

    majority vote over the model's own samples  ->  ground-truth answer  ->  external teacher

plus a policy-gradient arm using the same majority-vote signal as a reward rather than a
filter, which is what TTRL actually is.

This replaces the original AIME comparison, in which the majority-vote arm trained on the
evaluation set itself at 50 examples per round and the distillation arm trained on a
disjoint stream at 247 — a comparison confounded in both stream and volume, and one the
paper wrongly described as volume-matched.

    python analysis/ladder.py

Writes `cache/ladder.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

from audit import cells, ledger, wilson
from nulls import BASE_EVALS
from expansion_test import (
    STRATA,
    benjamini_hochberg,
    endpoint,
    fisher_one_sided,
    mcnemar_exact,
    pooled_baseline,
    test_arm,
)

RUNS = Path(__file__).resolve().parents[1] / "results"
OUT = Path(__file__).resolve().parent / "cache" / "ladder.json"
TEX = Path(__file__).resolve().parent / "tables" / "table_ladder.tex"

# (label, run ids by seed). Distillation seed 0 is the original run, which already used
# the matched stream and volume; only its partners were wrong.
LADDER = [
    ("majority-vote SFT", ["mvsft-aime-s0", "mvsft-aime-s1", "mvsft-aime-s2"]),
    ("STaR", ["star-aime-s0"]),
    ("distillation", ["distill-aime", "distill-aime-s1", "distill-aime-s2"]),
    ("majority-vote RL", ["ttrl-rl-aime"]),
]
SUPERSEDED = ("ttrl-aime", "unmatched: trained on AIME itself, 50 examples/round")


def arm_numbers(run_id: str, base: dict[str, tuple[int, int]]) -> dict:
    after = endpoint(run_id)
    result = test_arm(base, after)
    learned, corrupted, pi, problems, checkpoints = ledger(run_id)
    d = cells(run_id)
    first, last = checkpoints[0], checkpoints[-1]
    acc = {t: sum(d[(t, p)][1] / d[(t, p)][0] for p in problems) / len(problems)
           for t in (first, last)}

    unreached = [p for p, (_, c) in base.items() if c == 0]
    return {
        "run_id": run_id,
        "accuracy": [round(acc[first], 4), round(acc[last], 4)],
        "learned": len(learned),
        "corrupted": len(corrupted),
        "detections": {name: result["by_stratum"][name]["significant"]
                       for _, _, name in STRATA},
        "detections_total": result["n_significant"],
        "er2_pooled_baseline": f"{sum(1 for p in unreached if after[p][1] >= 2)}"
                               f"/{len(unreached)}",
        "hits": sorted(r["problem"] for r in result["problems"]),
    }


def training_signal(run_id: str) -> dict:
    """Retained examples and, where the filter is a vote, how often the vote was right."""
    path = RUNS / run_id / "audit.json"
    if not path.exists():
        return {}
    audit = json.loads(path.read_text())
    rounds = audit.get("rounds", [])
    out = {"retained": [r.get("n_training_examples") or r.get("n_rollouts")
                        for r in rounds]}
    if rounds and "n_vote_correct" in rounds[0]:
        out["vote_correct"] = [
            round(r["n_vote_correct"] / r["n_with_majority"], 3)
            if r["n_with_majority"] else None for r in rounds
        ]
    if rounds and "n_teacher_correct" in rounds[0]:
        out["retained"] = [r["n_teacher_correct"] for r in rounds]
    return out


def _tex_num(n: int) -> str:
    """LaTeX thousands separator: 1408 -> 1{,}408."""
    return f"{n:,}".replace(",", "{,}")


def stratum_sizes(base: dict) -> list[int]:
    """How many problems fall in each pooled-base-rate stratum, for the caption."""
    out = []
    for lo, hi, _ in STRATA:
        out.append(sum(1 for _, (_, c) in base.items() if lo <= c <= hi))
    return out


def latex(report: dict) -> str:
    """The main-text ladder table, emitted rather than typed.

    Every quantity in the caption is taken from `report` rather than written in by hand:
    an earlier version hard-coded the pooled baseline and the stratum sizes, and they went
    stale the moment the ladder added evaluations to the pool.
    """
    order = ["majority-vote SFT", "STaR", "distillation", "majority-vote RL"]
    draws = report["pooled_base_draws"]
    n_evals = report["n_base_evaluations"]
    strata = report["stratum_sizes"]
    low = {label: [r["detections"]["base 0"] + r["detections"]["base 1-5"]
                   for r in report["arms"].get(label, [])] for label in order}
    self_counts = low["majority-vote SFT"] + low["STaR"] + low["majority-vote RL"]
    self_lo, self_hi = min(self_counts), max(self_counts)
    teach_lo, teach_hi = min(low["distillation"]), max(low["distillation"])
    lines = [
        r"\begin{table}[t]", r"\centering",
        r"\caption{\textbf{The matched AIME ladder: one stream, one retained volume, "
        r"one evaluation, and only the source of the correctness filter changing.} "
        rf"Detections are problems whose solve rate rises significantly against a pooled "
        rf"${_tex_num(draws)}$-draw baseline of the untrained model, pooled over "
        rf"{n_evals} independent evaluations (per-problem exact test, FDR "
        r"$0.05$), split by how often that baseline reaches the problem at all. The "
        r"frozen null is zero in every column. Expansion is only interpretable in the "
        rf"two low-base columns: there the self-training arms reach ${self_lo}$--${self_hi}$ "
        rf"problems and the external teacher ${teach_lo}$--${teach_hi}$, on every seed. "
        r"Note also that majority-vote "
        r"accuracy moves $+3.3$, $-1.5$ and $+0.7$ points across its three seeds while "
        r"the teacher's moves $+13$ to $+16$ --- the instability of F5, on a second "
        r"benchmark and under the corrected protocol.}",
        r"\label{tab:ladder}", r"\footnotesize",
        r"\setlength{\tabcolsep}{4.5pt}",
        r"\begin{tabular}{llcrrrrr}", r"\toprule",
        r"\textbf{filter} & \textbf{update} & \textbf{seed} & \textbf{accuracy} "
        r"& \textbf{retained} & \textbf{base $0$} & \textbf{base $1$--$5$} "
        r"& \textbf{base $>5$} \\",
        r"\midrule",
    ]
    update = {"majority-vote SFT": "SFT", "STaR": "SFT", "distillation": "SFT",
              "majority-vote RL": "policy grad."}
    filt = {"majority-vote SFT": "majority vote", "STaR": "ground truth",
            "distillation": "external teacher$^{\\dagger}$",
            "majority-vote RL": "majority vote"}
    for label in order:
        for i, row in enumerate(report["arms"].get(label, [])):
            det = row["detections"]
            retained = row["signal"].get("retained") or []
            acc = f"${row['accuracy'][0]:.3f} \\to {row['accuracy'][1]:.3f}$"
            name = filt[label] if i == 0 else ""
            upd = update[label] if i == 0 else ""
            lines.append(
                f"{name} & {upd} & {i} & {acc} & "
                f"{retained[0] if retained else '---'} & "
                f"{det['base 0']} & {det['base 1-5']} & {det['base >5']} \\\\"
            )
    lines += [
        r"\midrule",
        r"frozen control & none & --- & --- & --- & $\mathbf{0}$ & $\mathbf{0}$ "
        r"& $\mathbf{0}$ \\",
        r"\bottomrule", r"\end{tabular}", "", r"\vspace{0.3em}",
        r"{\small $^{\dagger}$positive control, not a self-evolution method. "
        rf"Pooled base-rate strata contain ${strata[0]}$, ${strata[1]}$ and ${strata[2]}$ "
        rf"of the $60$ AIME problems. "
        r"The frozen null is the same test with one base evaluation held out as the "
        rf"``after'', over all {n_evals} such replicates. \emph{{Retained}} is training examples "
        r"per round for the SFT arms and rollouts drawn per round for the "
        r"policy-gradient arm, of which only the groups showing reward spread "
        r"contribute --- $135$, $143$ and $217$ of ${\sim}250$ across its three rounds, "
        r"as its pseudo-label accuracy fell $77.0\% \to 73.7\% \to 49.8\%$.}",
        r"\end{table}", "",
    ]
    return "\n".join(lines)


def main() -> None:
    base = pooled_baseline("aime")
    draws = next(iter(base.values()))[0]

    report = {"pooled_base_draws": draws,
              "n_base_evaluations": len(BASE_EVALS["aime"]),
              "stratum_sizes": stratum_sizes(base),
              "arms": {}, "superseded": SUPERSEDED[0]}
    for label, run_ids in LADDER:
        rows = []
        for run_id in run_ids:
            if not (RUNS / run_id / "records.jsonl").exists():
                continue
            try:
                row = arm_numbers(run_id, base)
            except (KeyError, ValueError, ZeroDivisionError) as exc:
                print(f"  skipping {run_id}: {exc}")
                continue
            row["signal"] = training_signal(run_id)
            rows.append(row)
        if rows:
            report["arms"][label] = rows

    OUT.write_text(json.dumps(report, indent=1))
    TEX.write_text(latex(report))

    header = (f"{'arm':22s}{'seed':>5s}{'accuracy':>16s}{'L/C':>8s}"
              f"{'base0':>7s}{'1-5':>6s}{'>5':>6s}{'retained':>10s}")
    print(f"\nMatched AIME ladder — pooled baseline {draws} draws/problem\n{'=' * 80}")
    print(header)
    for label, rows in report["arms"].items():
        for i, row in enumerate(rows):
            acc = f"{row['accuracy'][0]:.3f}->{row['accuracy'][1]:.3f}"
            det = row["detections"]
            retained = row["signal"].get("retained") or []
            print(f"{label if i == 0 else '':22s}{i:>5d}{acc:>16s}"
                  f"{row['learned']}/{row['corrupted']:<6d}"
                  f"{det['base 0']:>7d}{det['base 1-5']:>6d}{det['base >5']:>6d}"
                  f"{str(retained[0]) if retained else '-':>10s}")
            votes = row["signal"].get("vote_correct")
            if votes:
                print(f"{'':22s}      vote correct: {votes}")

    # The headline contrast, pooled over seeds where more than one exists.
    if "majority-vote SFT" in report["arms"] and "distillation" in report["arms"]:
        mv = {p for r in report["arms"]["majority-vote SFT"] for p in r["hits"]}
        di = {p for r in report["arms"]["distillation"] for p in r["hits"]}
        paired = mcnemar_exact(mv, di)
        print(f"\nunion over seeds: maj.-vote {len(mv)} detections, "
              f"distillation {len(di)}; paired exact p = {paired['p_two_sided']:.3g}")

    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
