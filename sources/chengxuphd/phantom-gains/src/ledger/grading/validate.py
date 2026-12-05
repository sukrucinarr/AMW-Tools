"""Measure the grader's error rate against human labels.

Why this exists: the audit's headline numbers count problems flipping between correct
and incorrect. A grader wrong on 3% of outputs manufactures roughly six spurious flips
per 200 problems, which is the same order as the real transition counts we intend to
report. Until the grader's error rate is measured and shown to sit below the no-op
noise floor, no CLR number is defensible.

The sample is stratified rather than random, for two reasons:

- A weak pilot model gets most problems wrong, so a random draw is almost entirely
  auto-incorrect and says nothing about false positives.
- Errors concentrate in the fallback extraction paths. `answer_is` and `last_number`
  fire when the model did not emit \\boxed{}, and `last_number` in particular is a
  guess. Over-sampling them finds failures where they live.

Usage:
    python -m ledger.grading.validate emit  --records runs/<id>/records.jsonl --n 100
    # a human fills in "human_correct" in the emitted file
    python -m ledger.grading.validate score --labels docs/grader_labels.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from ..config import DOCS_DIR
from ..data.math500 import load_subset
from ..records import read_records
from .verify import extract_answer

DEFAULT_LABELS = DOCS_DIR / "grader_labels.jsonl"
LABEL_KEY = "human_correct"


def emit_for_labeling(
    records_path: Path, out_path: Path = DEFAULT_LABELS, n: int = 100, seed: int = 0
) -> int:
    """Write a stratified sample of graded generations for a human to check."""
    gold = {p.problem_id: p.answer for p in load_subset()}

    strata: dict[tuple[bool, str], list[dict]] = defaultdict(list)
    for record in read_records(records_path):
        _, method = extract_answer(record.raw_output)
        strata[(record.correct, method)].append(
            {
                "problem_id": record.problem_id,
                "gold": gold.get(record.problem_id, ""),
                "extracted": record.extracted_answer,
                "auto_correct": record.correct,
                "extraction_method": method,
                "output_tail": record.raw_output[-600:],
                LABEL_KEY: None,  # <- fill this in: true or false
            }
        )

    if not strata:
        raise ValueError(f"no records in {records_path}")

    # Equal share per stratum, so rare-but-dangerous paths are not drowned out by the
    # dominant "auto-incorrect, boxed" bucket.
    rng = random.Random(seed)
    per_stratum = max(1, n // len(strata))
    sample: list[dict] = []
    for key in sorted(strata, key=lambda k: (k[0], k[1])):
        bucket = strata[key]
        sample.extend(rng.sample(bucket, min(per_stratum, len(bucket))))

    rng.shuffle(sample)  # unordered, so the labeller is not primed by the auto verdict
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for row in sample[:n]:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return min(len(sample), n)


@dataclass(slots=True)
class GraderReport:
    n_labelled: int
    agreement: float
    false_positives: int  # graded correct, human says wrong — inflates apparent learning
    false_negatives: int  # graded wrong, human says correct — inflates apparent corruption
    error_rate: float
    by_extraction: dict[str, dict[str, int]]

    def expected_spurious_flips(self, n_problems: int) -> float:
        """Rough count of transitions the grader alone could manufacture per checkpoint."""
        return self.error_rate * n_problems

    def summary(self, n_problems: int = 200) -> str:
        return "\n".join(
            [
                f"Grader validation on {self.n_labelled} hand-labelled generations",
                f"  agreement    {self.agreement:.1%}",
                f"  error rate   {self.error_rate:.1%}  "
                f"(FP {self.false_positives}, FN {self.false_negatives})",
                f"  => up to ~{self.expected_spurious_flips(n_problems):.1f} spurious "
                f"transitions per {n_problems}-problem checkpoint",
                "  by extraction method: "
                + ", ".join(
                    f"{m}: {c['errors']}/{c['n']}" for m, c in sorted(self.by_extraction.items())
                ),
            ]
        )


def score_labels(labels_path: Path = DEFAULT_LABELS) -> GraderReport:
    rows = [
        json.loads(line)
        for line in labels_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    labelled = [r for r in rows if r.get(LABEL_KEY) is not None]
    if not labelled:
        raise ValueError(
            f"no rows in {labels_path} have {LABEL_KEY!r} filled in "
            f"({len(rows)} rows await labelling)"
        )

    false_positives = sum(1 for r in labelled if r["auto_correct"] and not r[LABEL_KEY])
    false_negatives = sum(1 for r in labelled if not r["auto_correct"] and r[LABEL_KEY])
    errors = false_positives + false_negatives

    by_method: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "errors": 0})
    for row in labelled:
        bucket = by_method[row.get("extraction_method", "unknown")]
        bucket["n"] += 1
        bucket["errors"] += int(row["auto_correct"] != row[LABEL_KEY])

    n = len(labelled)
    return GraderReport(
        n_labelled=n,
        agreement=1 - errors / n,
        false_positives=false_positives,
        false_negatives=false_negatives,
        error_rate=errors / n,
        by_extraction=dict(by_method),
    )


def extraction_census(records_path: Path) -> Counter:
    """How answers are being found, per checkpoint — a free sanity check.

    A checkpoint where \\boxed{} usage collapses will lose accuracy for formatting
    reasons rather than capability reasons, and the ledger would score that as
    corruption. This makes the shift visible without any labelling effort.
    """
    census: Counter = Counter()
    for record in read_records(records_path):
        _, method = extract_answer(record.raw_output)
        census[(record.checkpoint_t, method)] += 1
    return census


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    emit = sub.add_parser("emit", help="sample generations for hand labelling")
    emit.add_argument("--records", type=Path, required=True)
    emit.add_argument("--out", type=Path, default=DEFAULT_LABELS)
    emit.add_argument("--n", type=int, default=100)

    score = sub.add_parser("score", help="score filled-in labels")
    score.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    score.add_argument("--n-problems", type=int, default=200)

    census = sub.add_parser("census", help="extraction-method breakdown per checkpoint")
    census.add_argument("--records", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "emit":
        count = emit_for_labeling(args.records, args.out, args.n)
        print(f"Wrote {count} rows to {args.out}. Fill in {LABEL_KEY!r} then run `score`.")
    elif args.command == "score":
        print(score_labels(args.labels).summary(args.n_problems))
    else:
        for (t, method), count in sorted(extraction_census(args.records).items()):
            print(f"  checkpoint {t}  {method:<12} {count}")


if __name__ == "__main__":
    main()
