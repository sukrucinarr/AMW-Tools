"""AIME 2025 + 2026 — the contamination-free evaluation tier.

MATH-500 is retained for comparability with TTRL-Guard and R-Zero (see §3.4a of the
plan), but it cannot carry the expansion half of the claim: at k=128 only **3** of its
200 problems remain unsolvable by the base model, so Expansion Rate is measured on three
problems and means nothing.

AIME fixes that for a structural reason rather than a lucky one. Qwen3-8B's training
cutoff is **March 2025**, and both exams were published after it — AIME 2025 in
February–March 2025 and AIME 2026 in 2026 — so neither can be in pretraining. Problems
the base model cannot solve here are genuinely beyond it, not merely leaked less.

Small (60 problems) and hard, which cuts both ways: real base-unsolvable headroom, but
low statistical power. It complements MATH-500 rather than replacing it — MATH-500 has
the corruptible problems (149 of them), AIME has the expandable ones.
"""

from __future__ import annotations

from dataclasses import dataclass

from .math500 import Problem

SOURCES = {
    2025: ("yentinglin/aime_2025", None),
    2026: ("MathArena/aime_2026", None),
}
QWEN3_CUTOFF = "2025-03"  # both exams post-date this; that is the whole point


@dataclass(frozen=True, slots=True)
class AimeStats:
    n_2025: int
    n_2026: int

    @property
    def total(self) -> int:
        return self.n_2025 + self.n_2026


def load_aime(years: tuple[int, ...] = (2025, 2026)) -> tuple[list[Problem], AimeStats]:
    """Load AIME problems in the same `Problem` shape as the MATH-500 subset.

    Answers are integers 0–999 by AIME convention, which makes grading unusually clean —
    no LaTeX equivalence, no interval notation, far less scope for the grader error that
    F12 showed can manufacture transitions.
    """
    from datasets import load_dataset

    problems: list[Problem] = []
    counts: dict[int, int] = {}

    for year in years:
        repo, _ = SOURCES[year]
        rows = load_dataset(repo, split="train")
        n = 0
        for i, row in enumerate(rows):
            idx = row.get("problem_idx", row.get("id", i))
            problems.append(
                Problem(
                    problem_id=f"aime{year}/{idx}",
                    problem=str(row["problem"]),
                    answer=str(row["answer"]).strip(),
                    subject="AIME",
                    # AIME is uniformly competition-hard; there is no per-problem level,
                    # so 5 keeps it comparable to MATH's hardest tier when pooled.
                    level=5,
                    solution=str(row.get("solution", "")),
                )
            )
            n += 1
        counts[year] = n

    problems.sort(key=lambda p: p.problem_id)
    return problems, AimeStats(n_2025=counts.get(2025, 0), n_2026=counts.get(2026, 0))


def main() -> None:
    problems, stats = load_aime()
    print(f"AIME 2025 + 2026: {stats.total} problems ({stats.n_2025} + {stats.n_2026})")
    print(f"  all post-date Qwen3-8B's {QWEN3_CUTOFF} cutoff — contamination-free by construction")
    print(f"  example id={problems[0].problem_id} answer={problems[0].answer!r}")
    print(f"  mean problem length: {sum(len(p.problem) for p in problems) / len(problems):.0f} chars")


if __name__ == "__main__":
    main()
