"""Run one request file against several models and score them against expected answers.

This is the loop you will spend most of your time in: change one thing, measure,
keep it or throw it away. Without a scoreboard you are guessing.

Usage:
    .venv/bin/python eval/compare_models.py <request.json> <expected.json> <model> [model ...]

`expected.json` maps each question id to its correct answer: an option name for
a choice, a level index for a score, true/false for a noul. Keys starting with
"_" are ignored, and a null answer means "run it but don't grade it".

Models are loaded one at a time in this process. If you are comparing large
models on a machine with unified memory, run one per process instead.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

# Running this as a script puts eval/ on sys.path, not the repo root, so the
# invocation in the docstring above could not import ots at all.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ots.engine import SystemOneEngine, question_from_dict


def _as_bool(expected) -> bool:
    """Ground truth for a noul, accepting JSON true/false and the strings.

    `bool(expected)` would be wrong: bool("no") and bool("false") are both
    True, so a correct "no" would grade as a miss and an incorrect "yes" as a
    hit - the scoreboard reporting the exact opposite of the truth.
    """
    if isinstance(expected, bool):
        return expected
    if isinstance(expected, str):
        lowered = expected.strip().lower()
        if lowered in {"true", "yes", "y", "1"}:
            return True
        if lowered in {"false", "no", "n", "0"}:
            return False
        raise ValueError(f"noul ground truth must be true/false, got {expected!r}")
    if isinstance(expected, (int, float)):
        return bool(expected)
    raise ValueError(f"noul ground truth must be true/false, got {expected!r}")


def grade(answer: dict, expected) -> tuple[bool, str]:
    """Return (correct?, a short human-readable rendering of what came back)."""
    if answer["type"] == "noul":
        got = answer["noul"] >= 0.5
        return got == _as_bool(expected), f"{'yes' if got else 'no':>3} p={answer['noul']:.3f}"

    if answer["type"] == "choice":
        got = answer["choice"]
        p = answer["probabilities"][got]
        return got == expected, f"{got} p={p:.3f}"

    # The modal level, not round(score). `score` is an expectation, so a model
    # split evenly between levels 0 and 2 gives 1.0 - naming the one level it
    # assigned no probability at all. Python's round() is also banker's
    # rounding, which would grade 2.5 and 3.5 inconsistently.
    probabilities = answer["probabilities"]
    got = int(max(probabilities, key=lambda k: probabilities[k]))
    return got == expected, f"level {got} (score={answer['score']:.2f})"


def main() -> None:
    request = json.loads(Path(sys.argv[1]).read_text())
    expected = json.loads(Path(sys.argv[2]).read_text())
    model_ids = sys.argv[3:]

    questions = {qid: question_from_dict(q) for qid, q in request["questions"].items()}
    # Keys starting with "_" are notes; a null expected answer means "not graded".
    graded = {k: v for k, v in expected.items() if not k.startswith("_") and v is not None}
    question_ids = [q for q in questions if q in graded]
    ungraded = [q for q in questions if q not in graded]
    if ungraded:
        print(f"note: {len(ungraded)} question(s) have no ground truth and are not graded: {', '.join(ungraded)}")
    # Check before loading any model: otherwise a mismatched expected.json costs
    # every model's run time and then dies formatting the empty table.
    if not question_ids:
        raise SystemExit(
            f"no question has ground truth to grade against. The request defines "
            f"{sorted(questions)}; expected.json supplies non-null answers for "
            f"{sorted(graded)}."
        )

    results: dict[str, dict] = {}
    for model_id in model_ids:
        print(f"\nloading {model_id} ...", flush=True)
        engine = SystemOneEngine(model_id)
        start = time.perf_counter()
        out = engine.evaluate(request["state"], questions)
        elapsed = time.perf_counter() - start
        results[model_id] = {"answers": out["answers"], "seconds": elapsed, "usage": out["usage"]}
        del engine

    width = max(len(q) for q in question_ids) + 2
    print("\n" + "=" * (width + 30 * len(model_ids)))
    header = f"{'question':<{width}}" + "".join(f"{m.split('/')[-1]:<30}" for m in model_ids)
    print(header)
    print("=" * (width + 30 * len(model_ids)))

    scores = dict.fromkeys(model_ids, 0)
    for qid in question_ids:
        row = f"{qid:<{width}}"
        for model_id in model_ids:
            ok, rendering = grade(results[model_id]["answers"][qid], expected[qid])
            scores[model_id] += ok
            row += f"{('OK  ' if ok else 'X   ') + rendering:<30}"
        print(row)

    print("-" * (width + 30 * len(model_ids)))
    total = len(question_ids)
    print(f"{'correct':<{width}}" + "".join(f"{f'{scores[m]}/{total}':<30}" for m in model_ids))
    latencies = [f"{results[m]['seconds'] * 1000:.0f} ms" for m in model_ids]
    print(f"{'latency':<{width}}" + "".join(f"{value:<30}" for value in latencies))


if __name__ == "__main__":
    main()
