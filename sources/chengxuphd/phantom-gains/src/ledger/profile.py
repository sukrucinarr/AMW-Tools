"""Base-model difficulty profile: does the evaluation set have headroom for an audit?

The ledger can only observe what the base model leaves room for:

- A problem the base model **already solves** is the only kind that can be *corrupted*.
- A problem it **cannot solve at any k** is the only kind that can demonstrate genuine
  *expansion*.
- A problem it solves *sometimes* but not at pass@1 is the raw material for
  *sharpening* — the consolidation-vs-expansion distinction lives here.

If the base model sits at ~100% on the evaluation set, none of these categories has
members and CLR is undefined no matter how the method behaves. That is a property of the
benchmark-model pairing, not of self-evolution, and it has to be measured before
committing to a benchmark — otherwise the audit produces a confident zero.

Usage:
    python -m ledger.profile --model Qwen/Qwen3-8B --n-problems 200 --k 8
"""

from __future__ import annotations

import argparse
import time
from collections import Counter

from .config import DOCS_DIR, TINKER_PRICING, WORKHORSE_MODEL, EvalConfig
from .data.benchmarks import load_benchmark
from .evaluate import actual_cost, evaluate_checkpoint
from .ledger import StateBand
from .records import MODE_SAMPLED, RecordWriter, read_records, write_json_atomic


def profile_base_model(
    model: str = WORKHORSE_MODEL,
    *,
    n_problems: int = 200,
    k: int = 8,
    max_tokens: int = 1_500,
    temperature: float = 0.8,
    max_inflight: int = 64,
    run_id: str | None = None,
    benchmark: str = "math500",
    via_zero_lora: bool = True,
) -> dict:
    from .backends.tinker_trainer import TinkerTrainer

    run_id = run_id or f"profile-{benchmark}-{model.split('/')[-1]}-n{n_problems}k{k}"
    from .config import RUNS_DIR

    run_dir = RUNS_DIR / run_id
    records_path = run_dir / "records.jsonl"
    if records_path.exists():
        records_path.unlink()

    problems = load_benchmark(benchmark, n=n_problems)
    config = EvalConfig(
        model=model,
        k=k,
        temperature=temperature,
        max_tokens=max_tokens,
        n_problems=n_problems,
        include_greedy=False,  # the distribution is what matters, not the binary view
    )

    generator = TinkerTrainer(model, rank=8).base_sampler(
        max_inflight=max_inflight, via_zero_lora=via_zero_lora
    )
    started = time.time()
    with RecordWriter(records_path) as writer:
        evaluate_checkpoint(
            generator,
            problems,
            run_id=run_id,
            method="profile",
            checkpoint_t=0,
            config=config,
            writer=writer,
            chunk_size=max_inflight,
        )
    elapsed = time.time() - started

    # Fold to per-problem solve rates.
    counts: dict[str, list[int]] = {}
    for record in read_records(records_path):
        if record.mode != MODE_SAMPLED:
            continue
        slot = counts.setdefault(record.problem_id, [0, 0])
        slot[0] += 1
        slot[1] += int(record.correct)
    rates = {pid: correct / n for pid, (n, correct) in counts.items()}

    band = StateBand.from_k(k)
    buckets = Counter()
    for rate in rates.values():
        if rate == 0.0:
            buckets["unsolvable_at_k"] += 1
        elif rate >= band.theta_hi:
            buckets["solved"] += 1
        elif rate < band.theta_lo:
            buckets["reachable_not_solved"] += 1
        else:
            buckets["in_dead_band"] += 1

    by_level: dict[int, list[float]] = {}
    for problem in problems:
        by_level.setdefault(problem.level, []).append(rates.get(problem.problem_id, 0.0))

    total = len(rates)
    report = {
        "run_id": run_id,
        "model": model,
        "n_problems": total,
        "k": k,
        "band": [round(band.theta_lo, 4), round(band.theta_hi, 4)],
        "mean_solve_rate": round(sum(rates.values()) / total, 4) if total else 0.0,
        "elapsed_seconds": round(elapsed, 1),
        "cost": actual_cost(records_path),
        "buckets": dict(buckets),
        "headroom": {
            # Problems that can be corrupted / can show expansion / can be sharpened.
            "corruptible": buckets["solved"],
            "expansion_candidates": buckets["unsolvable_at_k"],
            "sharpening_candidates": buckets["reachable_not_solved"] + buckets["in_dead_band"],
        },
        "mean_by_level": {
            level: round(sum(values) / len(values), 3)
            for level, values in sorted(by_level.items())
        },
    }
    write_json_atomic(run_dir / "profile.json", report)
    return report


def _print(report: dict) -> None:
    print(f"\n{'=' * 68}\nBASE-MODEL PROFILE — {report['model']}\n{'=' * 68}")
    print(
        f"{report['n_problems']} problems, k={report['k']}, "
        f"{report['elapsed_seconds']}s, ${report['cost']['usd']:.3f}"
    )
    print(f"mean solve rate {report['mean_solve_rate']:.3f}   band {report['band']}")

    total = report["n_problems"]
    print("\nsolve-rate distribution:")
    for name, count in sorted(report["buckets"].items(), key=lambda kv: -kv[1]):
        print(f"  {name:<24} {count:>4}  ({count / total:.0%})")

    head = report["headroom"]
    print("\nAUDIT HEADROOM:")
    print(f"  corruptible (already solved)     {head['corruptible']:>4}  <- CLR numerator source")
    print(f"  learnable (not yet solved)       {total - head['corruptible']:>4}  <- CLR denominator source")
    print(f"  expansion candidates (0 at k)    {head['expansion_candidates']:>4}")
    print(f"  sharpening candidates            {head['sharpening_candidates']:>4}")

    print("\nmean solve rate by level:")
    for level, mean in report["mean_by_level"].items():
        print(f"  level {level}  {mean:.3f}")

    if head["corruptible"] < 20 or head["expansion_candidates"] < 20:
        print(
            "\n  ** WARNING: thin headroom. With few corruptible or few unsolvable "
            "problems,\n     CLR and Expansion Rate will be dominated by noise. "
            "Consider a harder\n     benchmark (AIME, MATH-Beyond) or a weaker backbone."
        )
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=WORKHORSE_MODEL)
    parser.add_argument("--n-problems", type=int, default=200)
    parser.add_argument("--k", type=int, default=8)
    parser.add_argument("--max-tokens", type=int, default=1_500)
    parser.add_argument("--max-inflight", type=int, default=64)
    parser.add_argument("--benchmark", choices=("math500","aime","hardband","hardband-l"), default="math500")
    parser.add_argument("--estimate-only", action="store_true")
    args = parser.parse_args()

    if args.estimate_only:
        pricing = TINKER_PRICING[args.model]
        tokens = args.n_problems * args.k * 500  # measured mean completion length
        print(f"~{tokens / 1e6:.2f}M sample tokens -> ${pricing.cost(0, tokens):.2f}")
        return

    _print(
        profile_base_model(
            args.model,
            n_problems=args.n_problems,
            k=args.k,
            max_tokens=args.max_tokens,
            max_inflight=args.max_inflight,
            benchmark=args.benchmark,
        )
    )


if __name__ == "__main__":
    main()
