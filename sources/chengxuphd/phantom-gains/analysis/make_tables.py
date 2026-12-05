"""Emit `tables/tables_appendix.tex`: the two long appendix tables, from the cache.

    python analysis/make_tables.py
"""
from __future__ import annotations

import math
from pathlib import Path

from audit import axes_of, cells

OUT = Path(__file__).resolve().parent / "tables" / "tables_appendix.tex"

ARMS = [("STaR", "star-hbl", "band"), ("maj.-vote SFT", "ttrl-hbl", "band"),
        ("Distillation$^\\dagger$", "distill-hbl", "band"),
        ("maj.-vote RL", "ttrl-rl-band175", "band (175)"),
        ("STaR", "star-full", "MATH-500"), ("maj.-vote SFT", "ttrl-full", "MATH-500"),
        ("maj.-vote SFT", "mvsft-aime-s0", "AIME"), ("STaR", "star-aime-s0", "AIME"),
        ("Distillation$^\\dagger$", "distill-aime", "AIME"),
        ("maj.-vote RL$^{\\ddagger}$", "ttrl-rl-aime", "AIME")]


def per_checkpoint(run, z=2.0, k=128):
    d = cells(run)
    problems, checkpoints = axes_of(run)
    pi = {(t, p): d[(t, p)][1] / d[(t, p)][0]
          for t in checkpoints for p in problems if d.get((t, p)) and d[(t, p)][0]}
    hi, lo = 0.5 + z * math.sqrt(1 / (4 * k)), 0.5 - z * math.sqrt(1 / (4 * k))
    first = {p: ("S" if pi[(checkpoints[0], p)] >= 0.5 else "U") for p in problems}
    state = dict(first)
    rows = []
    for t in checkpoints:
        if t != checkpoints[0]:
            for p in problems:
                v = pi.get((t, p))
                if v is None:
                    continue
                state[p] = "S" if v >= hi else ("U" if v < lo else state[p])
        rows.append((sum(pi[(t, p)] for p in problems) / len(problems),
                     sum(1 for p in problems if first[p] == "U" and state[p] == "S"),
                     sum(1 for p in problems if first[p] == "S" and state[p] == "U")))
    return rows


def trajectory_table() -> str:
    lines = [r"\begin{table}[h]", r"\centering",
             r"\caption{\textbf{Per-checkpoint accuracy and transition counts.} "
             r"Every headline number in the paper compares $t{=}0$ with $t{=}3$; this is "
             r"the path between them. Each count compares that checkpoint with checkpoint "
             r"$0$ under the ledger of Eq.~\ref{eq:band}; it is a running state, not a "
             r"cumulative total, so it can fall when a problem re-crosses the band, "
             r"and the final column of each block reproduces Table~\ref{tab:main}. "
             r"Distillation on the band peaks at round $1$ and declines under its own "
             r"truncation drift (F3); majority-vote SFT on the band peaks at round $2$ "
             r"in accuracy while its corruption count keeps rising. The AIME "
             r"policy-gradient row is retained for completeness only: that arm collapses "
             r"into unbounded repetition and is $76.4\%$ truncated at $t{=}3$, so its "
             r"transition counts are withdrawn (Appendix~\ref{app:rl}).}",
             r"\label{tab:trajectory}", r"\footnotesize",
             r"\setlength{\tabcolsep}{4pt}",
             r"\begin{tabular}{llrrrrrrrrrrrr}", r"\toprule",
             r"& & \multicolumn{4}{c}{mean accuracy} & \multicolumn{4}{c}{learned "
             r"vs $t_0$} & \multicolumn{4}{c}{corrupted vs $t_0$} \\",
             r"\cmidrule(lr){3-6}\cmidrule(lr){7-10}\cmidrule(lr){11-14}",
             r"arm & set & $t_0$ & $t_1$ & $t_2$ & $t_3$ & $t_0$ & $t_1$ & $t_2$ & $t_3$ "
             r"& $t_0$ & $t_1$ & $t_2$ & $t_3$ \\", r"\midrule"]
    for i, (name, run, bench) in enumerate(ARMS):
        if i == 3:
            lines.append(r"\midrule")
        rows = per_checkpoint(run)
        acc = " & ".join(f"{a:.3f}" for a, _, _ in rows)
        lrn = " & ".join(str(l) for _, l, _ in rows)
        cor = " & ".join(str(c) for _, _, c in rows)
        lines.append(f"{name} & {bench} & {acc} & {lrn} & {cor} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", "",
              r"\vspace{0.3em}", r"{\small $^{\dagger}$positive control, not a "
              r"self-evolution method. $^{\ddagger}$counts withdrawn: generation collapse "
              r"(Table~\ref{tab:rlseeds}).}", r"\end{table}"]
    return "\n".join(lines)


def candidates_table() -> str:
    runs = {"frozen": "noop-tinker-aime-Qwen3-8B-n60k128",
            "ttrl": "ttrl-aime", "distill": "distill-aime"}
    d = {k: cells(v) for k, v in runs.items()}
    problems, _ = axes_of(runs["frozen"])
    rows = []
    for p in problems:
        f0, f1 = d["frozen"].get((0, p), [0, 0])[1], d["frozen"].get((1, p), [0, 0])[1]
        t0, t3 = d["ttrl"].get((0, p), [0, 0])[1], d["ttrl"].get((3, p), [0, 0])[1]
        c0, c3 = d["distill"].get((0, p), [0, 0])[1], d["distill"].get((3, p), [0, 0])[1]
        if 0 in (f0, t0, c0):
            rows.append((p, f0, f1, t0, t3, c0, c3))
    half = (len(rows) + 1) // 2
    lines = [r"\begin{table}[h]", r"\centering",
             r"\caption{\textbf{Every AIME problem the base model does not reach, with "
             r"its correct-sample count under each arm.} Counts are out of $k{=}128$. A "
             r"row contributes to $\mathrm{ER}_m$ for an arm when its baseline column is "
             r"$0$ and its endpoint column is at least $m$. The frozen control is the "
             r"same untrained model evaluated twice, so its seven $0 \to 1$ rows are the "
             r"artifact of Section~\ref{sec:f2}; note that every one of them is exactly "
             r"$1$, and that no arm's genuine expansion is. Bold marks a row that counts "
             r"as expanded at $m \geq 2$.}",
             r"\label{tab:candidates}", r"\footnotesize",
             r"\setlength{\tabcolsep}{3pt}",
             # explicit inter-group space: a two-column group header is wider than its
             # two numeric columns, and LaTeX pads the last of them, so without this the
             # widest gap in a row falls *inside* a group rather than between two.
             r"\begin{tabular}{l rr@{\hskip 11pt} rr@{\hskip 11pt} rr"
             r"@{\hskip 20pt} l rr@{\hskip 11pt} rr@{\hskip 11pt} rr}", r"\toprule",
             r"& \multicolumn{2}{c}{frozen} & \multicolumn{2}{c}{maj.-vote} "
             r"& \multicolumn{2}{c}{distill.} & & \multicolumn{2}{c}{frozen} "
             r"& \multicolumn{2}{c}{maj.-vote} & \multicolumn{2}{c}{distill.} \\",
             r"\cmidrule(lr){2-3}\cmidrule(lr){4-5}\cmidrule(lr){6-7}"
             r"\cmidrule(lr){9-10}\cmidrule(lr){11-12}\cmidrule(lr){13-14}",
             r"problem & $t_0$ & $t_1$ & $t_0$ & $t_3$ & $t_0$ & $t_3$ & problem "
             r"& $t_0$ & $t_1$ & $t_0$ & $t_3$ & $t_0$ & $t_3$ \\", r"\midrule"]

    def fmt(r):
        pid = r[0].replace("aime", "").replace("/", "\\,/\\,")
        cells_ = []
        for base, end in ((r[1], r[2]), (r[3], r[4]), (r[5], r[6])):
            bold = base == 0 and end >= 2
            cells_.append(str(base))
            cells_.append(f"\\textbf{{{end}}}" if bold else str(end))
        return f"{pid} & " + " & ".join(cells_)

    for i in range(half):
        left = fmt(rows[i])
        right = fmt(rows[i + half]) if i + half < len(rows) else "& & & & & & "
        lines.append(f"{left} & {right} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", "",
              r"\vspace{0.3em}",
              "{\\small Base-unreached counts: frozen $%d$, majority-vote $%d$, "
              "distillation $%d$; the three differ because each arm's baseline is its "
              "own independent $k{=}128$ evaluation, which is the point of "
              "Section~\\ref{sec:f2}. The majority-vote columns are the superseded "
              "on-set arm of Table~\\ref{tab:expansion}, the arm whose $\\mathrm{ER}$ "
              "that section reports.}"
              % (sum(1 for r in rows if r[1] == 0), sum(1 for r in rows if r[3] == 0),
                 sum(1 for r in rows if r[5] == 0)),
              r"\end{table}"]
    return "\n".join(lines)


def greedy_flip_table() -> str:
    run = "noop-tinker-Qwen3-8B-n200k128"
    d = cells(run)
    problems, checkpoints = axes_of(run)
    rows = []
    for p in problems:
        g = [d[(t, p)][2] for t in checkpoints if d.get((t, p))]
        pi = [d[(t, p)][1] / d[(t, p)][0] for t in checkpoints
              if d.get((t, p)) and d[(t, p)][0]]
        if len(g) >= 2 and -1 not in g[:2] and g[0] != g[1]:
            rows.append((p.replace("math500/test/", ""), g[0], g[1], pi[0], pi[1]))
    rows.sort()
    half = (len(rows) + 1) // 2
    lines = [r"\begin{table}[h]", r"\centering",
             r"\caption{\textbf{Every problem whose greedy verdict changed between two "
             r"evaluations of the frozen model} (F1), MATH-500, $T{=}0$ with a fixed seed. "
             r"$\checkmark$ and $\times$ are the greedy verdicts; $\hat\pi$ is the "
             r"solve rate over $128$ samples at the same checkpoint. The point of the "
             r"table is the last two columns of each block: the underlying solve rate "
             r"barely moves --- it is a frozen model --- while the single-decode verdict "
             r"flips. Nine of these are scored as corruptions and six as learnings, "
             r"giving the $\textsc{clr} = 1.5$ of Section~\ref{sec:f1}.}",
             r"\label{tab:greedyflips}", r"\footnotesize",
             r"\setlength{\tabcolsep}{3.4pt}",
             r"\begin{tabular}{lccrr@{\hskip 10pt}lccrr}", r"\toprule",
             r"problem & $t_0$ & $t_1$ & $\hat\pi_0$ & $\hat\pi_1$ & problem & $t_0$ "
             r"& $t_1$ & $\hat\pi_0$ & $\hat\pi_1$ \\", r"\midrule"]
    mark = {1: r"$\checkmark$", 0: r"$\times$"}

    def fmt(r):
        short = r[0].replace("intermediate_algebra", "int_algebra") \
                    .replace("counting_and_probability", "counting_prob") \
                    .replace("number_theory", "num_theory")
        return (f"\\texttt{{{short.replace('_', chr(92) + '_')}}} & {mark[r[1]]} & "
                f"{mark[r[2]]} & {r[3]:.3f} & {r[4]:.3f}")

    for i in range(half):
        right = fmt(rows[i + half]) if i + half < len(rows) else "& & & & "
        lines.append(f"{fmt(rows[i])} & {right} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", "", r"\vspace{0.3em}",
              r"{\small Under the solve-rate estimator of Eq.~\ref{eq:band}, the same "
              r"$200$ problems yield $0$ learnings and $1$ corruption.}", r"\end{table}"]
    return "\n".join(lines)


def main() -> None:
    OUT.write_text(trajectory_table() + "\n\n" + candidates_table() + "\n\n"
                   + greedy_flip_table() + "\n")
    print(f"wrote {OUT.name}")


if __name__ == "__main__":
    main()
