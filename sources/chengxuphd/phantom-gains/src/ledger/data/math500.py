"""MATH-500 loader and the fixed 200-problem audit subset.

Why a subset at all: pass@k is the dominant cost of this project, and cost scales
linearly in the problem count. 200 problems at k=128 is ~$23 per checkpoint evaluation
on Qwen3-8B against ~$154 for the full 500 at k=256 — the difference between an
affordable audit and an $8,600 one.

Why a *fixed, released* subset: every method is compared on identical problems, and the
per-problem transition traces we publish are only reusable if others can line them up
against the same problem ids. The subset is generated once, committed, and never
resampled.

The sample is stratified by (subject, level) because the ledger needs both kinds of
problem to exist in it: CLR needs problems the base model already solves (they are the
only ones that *can* be corrupted), and Expansion Rate needs problems it cannot solve
at any k (the only ones that can demonstrate genuine expansion). An unstratified draw
from a model-dependent difficulty distribution risks starving one of them.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

HF_DATASET = "HuggingFaceH4/MATH-500"
SUBSET_DIR = Path(__file__).resolve().parents[3] / "data" / "subsets"
DEFAULT_SUBSET = SUBSET_DIR / "math500_200.json"
SUBSET_SEED = 20260809  # frozen; changing this invalidates cross-run comparability


@dataclass(frozen=True, slots=True)
class Problem:
    problem_id: str
    problem: str
    answer: str
    subject: str
    level: int
    solution: str = ""


def load_math500() -> list[Problem]:
    """Load the full MATH-500 split from HuggingFace."""
    from datasets import load_dataset  # imported lazily; heavy and not always needed

    rows = load_dataset(HF_DATASET, split="test")
    problems = []
    for row in rows:
        # `unique_id` looks like "test/algebra/1234.json" and is stable upstream, so we
        # key on it rather than on row order, which a dataset revision could change.
        raw_id = str(row.get("unique_id") or row.get("id") or "")
        problems.append(
            Problem(
                problem_id=f"math500/{raw_id.removesuffix('.json').lstrip('/')}",
                problem=row["problem"],
                answer=str(row["answer"]),
                subject=str(row.get("subject", "unknown")),
                level=int(row.get("level", 0) or 0),
                solution=str(row.get("solution", "")),
            )
        )
    return problems


def build_subset(problems: list[Problem], n: int = 200, seed: int = SUBSET_SEED) -> list[Problem]:
    """Deterministic stratified sample over (subject, level).

    Strata are filled proportionally with largest-remainder rounding, so the subset
    mirrors MATH-500's own difficulty mix rather than an arbitrary skew.
    """
    strata: dict[tuple[str, int], list[Problem]] = defaultdict(list)
    for problem in problems:
        strata[(problem.subject, problem.level)].append(problem)

    total = len(problems)
    keys = sorted(strata)
    exact = {key: len(strata[key]) * n / total for key in keys}
    quotas = {key: int(value) for key, value in exact.items()}

    remainder = n - sum(quotas.values())
    # Largest fractional part first; ties broken by the sorted key so this is stable.
    for key in sorted(keys, key=lambda k: (-(exact[k] - quotas[k]), k))[:remainder]:
        quotas[key] += 1

    rng = random.Random(seed)
    chosen: list[Problem] = []
    for key in keys:
        bucket = sorted(strata[key], key=lambda p: p.problem_id)
        chosen.extend(rng.sample(bucket, min(quotas[key], len(bucket))))

    return sorted(chosen, key=lambda p: p.problem_id)


def save_subset(problems: list[Problem], path: Path = DEFAULT_SUBSET) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset": HF_DATASET,
        "seed": SUBSET_SEED,
        "n": len(problems),
        "problems": [asdict(p) for p in problems],
    }
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")


def load_subset(path: Path = DEFAULT_SUBSET, n: int | None = None) -> list[Problem]:
    """Load the committed subset. This is what every evaluation should call.

    `n` takes a *spread* sample, not a prefix. The file is sorted by `problem_id`, which
    groups by subject, so `load_subset()[:8]` returns eight algebra problems rather than
    eight representative ones — a pilot on that slice measures the wrong thing. Taking
    every len/n-th item preserves the subject and difficulty mix, and stays deterministic.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found — build it once with `python -m ledger.data.math500`"
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    problems = [Problem(**row) for row in payload["problems"]]

    if n is None or n >= len(problems):
        return problems
    stride = len(problems) / n
    return [problems[int(i * stride)] for i in range(n)]


def main() -> None:
    problems = load_math500()
    subset = build_subset(problems)
    save_subset(subset)

    by_level: dict[int, int] = defaultdict(int)
    by_subject: dict[str, int] = defaultdict(int)
    for problem in subset:
        by_level[problem.level] += 1
        by_subject[problem.subject] += 1

    print(f"{len(problems)} problems -> {len(subset)} in {DEFAULT_SUBSET}")
    print("by level:  ", dict(sorted(by_level.items())))
    print("by subject:", dict(sorted(by_subject.items())))


if __name__ == "__main__":
    main()
