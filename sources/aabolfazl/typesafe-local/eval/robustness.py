"""Does the answer depend on the order you wrote the options in?

The output of a `choice` stays perfectly well-typed no matter what, which is
exactly what makes this worth measuring: the shape never tells you the number
moved. Permuting the option list is the cheapest adversarial test there is, and
it costs one extra request per ordering.

Reading a letter token is a multiple-choice prompt, and language models are
known to be biased selectors in that format. What this script measures is not
whether the bias exists but *when* it bites, and whether `confidence` warns you.

Run:
    .venv/bin/python eval/robustness.py
    .venv/bin/python eval/robustness.py --model mlx-community/Qwen3-1.7B-bf16
"""

from __future__ import annotations

import argparse
import itertools
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ots.engine import Choice, SystemOneEngine


class Case:
    def __init__(self, label: str, state: dict, question: str, options: dict[str, str], expected: str | None):
        self.label, self.state, self.question = label, state, question
        self.options, self.expected = options, expected


CASES = [
    Case(
        "clear · language named in the text",
        {"text": "This is a Python script that parses JSON and writes a CSV."},
        "What programming language is this about?",
        {"python": "Python", "java": "Java", "rust": "Rust", "go": "Go"},
        "python",
    ),
    Case(
        "clear · request stated outright",
        {"text": "The customer was charged twice and wants their money back."},
        "What does the customer want?",
        {"refund": "Money returned", "upgrade": "A better plan",
         "info": "Information", "cancel": "To cancel the account"},
        "refund",
    ),
    Case(
        "judgement · cause is not stated",
        {"ticket": "My payout failed three times this week. The bank says everything is fine on their end."},
        "What is the most likely cause of the failed payout?",
        {"bank": "The receiving bank rejected it.",
         "provider": "The payment provider had an incident.",
         "customer": "The customer's own details are wrong.",
         "unknown": "There is not enough evidence to say."},
        None,
    ),
]


def run_case(engine: SystemOneEngine, case: Case) -> dict:
    names = list(case.options)
    seen: dict[str, list[float]] = {n: [] for n in names}
    winners, confidences, low_mass = [], [], 0

    for order in itertools.permutations(names):
        answer = engine.evaluate(
            case.state,
            {"q": Choice(instructions=case.question, criteria={n: case.options[n] for n in order})},
        )["answers"]["q"]
        if answer["raw_mass"] < 0.9:
            low_mass += 1
        for n in names:
            seen[n].append(answer["probabilities"][n])
        winners.append(answer["choice"])
        confidences.append(answer["confidence"])

    return {
        "case": case,
        "orders": len(winners),
        "seen": seen,
        "winners": winners,
        "spread": max(max(v) - min(v) for v in seen.values()),
        "distinct_winners": sorted(set(winners)),
        "max_confidence": max(confidences),
        "agreement": max(winners.count(w) for w in set(winners)) / len(winners),
        "low_mass": low_mass,
    }


def report(result: dict) -> None:
    case = result["case"]
    print(f"\n  {case.label}")
    print(f"  {'-' * 68}")
    print(f"  {'option':<12}{'min':>8}{'mean':>8}{'max':>8}{'spread':>9}")
    for name, values in result["seen"].items():
        lo, hi = min(values), max(values)
        mark = "  <- expected" if name == case.expected else ""
        print(f"  {name:<12}{lo:>8.3f}{statistics.fmean(values):>8.3f}{hi:>8.3f}{hi - lo:>9.3f}{mark}")

    print(f"\n  {result['orders']} orderings · widest spread {result['spread']:.3f} · "
          f"winner stable in {result['agreement']:.0%}")
    if len(result["distinct_winners"]) > 1:
        print(f"  winners seen : {', '.join(result['distinct_winners'])}")
        print(f"  highest confidence reported on any single ordering: {result['max_confidence']:.3f}")
    if result["low_mass"]:
        print(f"  warning: {result['low_mass']} ordering(s) had raw_mass < 0.9")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    engine = SystemOneEngine(args.model) if args.model else SystemOneEngine()
    print(f"model: {engine.model_id}")
    print("\n" + "=" * 72)
    print("OPTION-ORDER ROBUSTNESS — identical options, every permutation")
    print("=" * 72)

    results = [run_case(engine, case) for case in CASES]
    for result in results:
        report(result)

    unstable = [r for r in results if len(r["distinct_winners"]) > 1]
    print("\n" + "=" * 72)
    print("READING")
    print("=" * 72)
    print(f"\n  {len(results) - len(unstable)}/{len(results)} cases were completely order-invariant.")

    if not unstable:
        print("  Nothing to flag on this fixture.")
        return

    worst = max(unstable, key=lambda r: r["spread"])
    print("\n  The cases that hold still are the ones whose answer is stated in the")
    print("  text. Where the answer is a judgement, order takes over: in")
    print(f"  '{worst['case'].label}' the same option moved by {worst['spread']:.3f}")
    print(f"  across orderings and the winner flipped between "
          f"{len(worst['distinct_winners'])} different options.")
    print("\n  The trap is that this does not look like uncertainty from the outside.")
    print(f"  The most confident single ordering in that case reported "
          f"{worst['max_confidence']:.3f}.")
    print("  `confidence` is computed within one ordering, so it cannot see the")
    print("  variance across orderings. A well-typed, high-confidence answer can be")
    print("  an artifact of the order you happened to write the criteria in.")
    print("\n  If a decision matters and the answer is not stated outright, average over")
    print("  a few permutations, or keep the option order frozen and calibrate against")
    print("  that exact order. Changing the option list is changing the question.")


if __name__ == "__main__":
    main()
