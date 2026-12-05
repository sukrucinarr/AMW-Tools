"""The evolution stream: MATH training problems the audited methods learn from.

Kept rigorously separate from the evaluation subset. If a method trained on problems we
later score it on, its "learned" transitions would be memorisation and its CLR would be
meaningless — so `load_stream` refuses to return a stream that overlaps the eval set,
rather than trusting that the upstream train/test split is clean.

Overlap is checked two ways, because either alone can miss:

- **By `unique_id`**, which catches an upstream split that leaked rows.
- **By normalised problem text**, which catches the same problem appearing under a
  different id — reformatted whitespace, a re-derived split, a mirror of the dataset.

The text check is the one that matters. MATH has circulated through many re-uploads and
id schemes are not stable across them.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .math500 import Problem, load_subset

HF_DATASET = "nlile/hendrycks-MATH-benchmark"
STREAM_SEED = 20260809


@dataclass(frozen=True, slots=True)
class StreamStats:
    n_available: int
    n_returned: int
    overlap_by_id: int
    overlap_by_text: int


def _fingerprint(text: str) -> str:
    """Whitespace- and case-insensitive hash, so cosmetic reformatting still collides."""
    normalised = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def load_stream(
    n: int | None = None,
    *,
    seed: int = STREAM_SEED,
    exclude: list[Problem] | None = None,
    min_level: int | None = None,
    expect_overlap: bool = False,
) -> tuple[list[Problem], StreamStats]:
    """Load evolution-stream problems, guaranteed disjoint from the evaluation set.

    Raises if any overlap is found. That is deliberate — a silent filter would hide a
    contaminated split, and the whole audit rests on this separation holding.
    """
    from datasets import load_dataset

    exclude = exclude if exclude is not None else load_subset()
    excluded_ids = {p.problem_id for p in exclude}
    excluded_text = {_fingerprint(p.problem) for p in exclude}

    rows = load_dataset(HF_DATASET, split="train")
    problems: list[Problem] = []
    overlap_by_id = 0
    overlap_by_text = 0

    for row in rows:
        raw_id = str(row.get("unique_id") or "").removesuffix(".json").lstrip("/")
        # Compare against BOTH id namespaces: an exclusion set may carry math500-style
        # ids (the eval subset) or mathtrain-style ids (anything selected out of this
        # same pool, e.g. the hard band). Checking only one silently misses the other —
        # which is exactly what happened, and only the text check caught it.
        candidate_ids = {f"math500/{raw_id}", f"mathtrain/{raw_id}"}
        text = str(row["problem"])

        if candidate_ids & excluded_ids:
            overlap_by_id += 1
            continue
        if _fingerprint(text) in excluded_text:
            overlap_by_text += 1
            continue
        if min_level is not None and int(row.get("level", 0) or 0) < min_level:
            continue

        problems.append(
            Problem(
                problem_id=f"mathtrain/{raw_id}",
                problem=text,
                answer=str(row["answer"]),
                subject=str(row.get("subject", "unknown")),
                level=int(row.get("level", 0) or 0),
                solution=str(row.get("solution", "")),
            )
        )

    # Overlap is fatal by default: for the MATH-500 eval subset it means the upstream
    # train/test split leaked. It is *expected* when the evaluation set was deliberately
    # carved out of this same pool (the hard band), where the right behaviour is to
    # filter it out — which the loop above already did — and carry on.
    if (overlap_by_id or overlap_by_text) and not expect_overlap:
        raise ValueError(
            f"evolution stream overlaps the evaluation set: {overlap_by_id} by id, "
            f"{overlap_by_text} by problem text. Training on evaluated problems would "
            f"make 'learned' transitions measure memorisation. Fix the split before "
            f"running anything."
        )

    stats = StreamStats(
        n_available=len(problems),
        n_returned=min(n, len(problems)) if n else len(problems),
        overlap_by_id=overlap_by_id,
        overlap_by_text=overlap_by_text,
    )

    if n is None or n >= len(problems):
        return problems, stats

    # Stride sample rather than a prefix: rows are grouped by subject, so a prefix would
    # give a topically lopsided stream (the same bug as F17 on the eval side).
    stride = len(problems) / n
    return [problems[int(i * stride)] for i in range(n)], stats


def main() -> None:
    from collections import Counter

    problems, stats = load_stream()
    print(f"{HF_DATASET} train split")
    print(f"  usable after disjointness filter: {stats.n_available}")
    print(f"  overlap with eval subset: {stats.overlap_by_id} by id, "
          f"{stats.overlap_by_text} by text")
    print(f"  by level:   {dict(sorted(Counter(p.level for p in problems).items()))}")
    print(f"  by subject: {dict(sorted(Counter(p.subject for p in problems).items()))}")


if __name__ == "__main__":
    main()
