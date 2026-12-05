"""The no-op control: re-evaluate a frozen model as if it were evolving.

This is the negative control the whole audit rests on. The model is never updated, so
every state transition the ledger reports for this run is a sampling artifact by
construction. That count is the noise floor, and no claim about any method's corruption
or learning is meaningful unless it clears it.

It is also the sharpest end-to-end test of the harness available, and it costs nothing
locally: if a frozen model appears to learn or corrupt problems in bulk, the bug is in
our code, not in self-evolution.

Usage:
    python -m ledger.controls.noop --model Qwen/Qwen3-0.6B --n-problems 20 --k 8
"""

from __future__ import annotations

import argparse
import time
from dataclasses import asdict

from ..config import LOCAL_PILOT_MODEL, RUNS_DIR, EvalConfig
from ..data.benchmarks import load_benchmark
from ..evaluate import actual_cost, evaluate_checkpoint
from ..ledger import build_ledger, measure_noise_floor
from ..records import MODE_GREEDY, MODE_SAMPLED, RecordWriter, write_json_atomic


def run_noop(
    model: str = LOCAL_PILOT_MODEL,
    *,
    n_problems: int = 20,
    k: int = 16,
    n_checkpoints: int = 3,
    max_tokens: int = 768,
    temperature: float = 0.8,
    batch_size: int = 48,
    run_id: str | None = None,
    backend: str = "local",
    max_inflight: int = 32,
    benchmark: str = "math500",
) -> dict:
    run_id = run_id or f"noop-{backend}-{benchmark}-{model.split('/')[-1]}-n{n_problems}k{k}"
    run_dir = RUNS_DIR / run_id
    records_path = run_dir / "records.jsonl"
    if records_path.exists():
        records_path.unlink()  # a control is cheap; always measure it fresh

    problems = load_benchmark(benchmark, n=n_problems)
    config = EvalConfig(
        model=model,
        k=k,
        temperature=temperature,
        max_tokens=max_tokens,
        n_problems=n_problems,
    )

    print(f"Loading {model} via {backend} ...")
    if backend == "tinker":
        from ..backends.tinker_backend import TinkerGenerator

        generator = TinkerGenerator(model, max_inflight=max_inflight)
        chunk_size = max_inflight
    else:
        from ..backends.local_hf import LocalHFGenerator

        generator = LocalHFGenerator(model, batch_size=batch_size)
        chunk_size = max(1, batch_size // max(1, k))

    started = time.time()
    with RecordWriter(records_path) as writer:
        for t in range(n_checkpoints):
            checkpoint_started = time.time()
            written = evaluate_checkpoint(
                generator,
                problems,
                run_id=run_id,
                method="noop",
                checkpoint_t=t,  # the model is identical at every t — that is the point
                config=config,
                writer=writer,
                chunk_size=chunk_size,
            )
            print(
                f"  checkpoint {t}: {written} records "
                f"in {time.time() - checkpoint_started:.0f}s"
            )
    elapsed = time.time() - started

    report: dict = {
        "run_id": run_id,
        "model": model,
        "config": asdict(config),
        "n_checkpoints": n_checkpoints,
        "elapsed_seconds": round(elapsed, 1),
        "cost": actual_cost(records_path),
    }

    for mode in (MODE_SAMPLED, MODE_GREEDY):
        summary = build_ledger(records_path, mode=mode)
        floor = measure_noise_floor(summary)
        report[mode] = {
            "accuracy_first": round(summary.accuracy_first, 4),
            "accuracy_last": round(summary.accuracy_last, 4),
            "band": [round(summary.band.theta_lo, 4), round(summary.band.theta_hi, 4)],
            "label_counts": summary.label_counts,
            "apparent_learned": floor.apparent_learned,
            "apparent_corrupted": floor.apparent_corrupted,
            "apparent_any_change": floor.apparent_any_change,
            "noise_rate": round(floor.rate, 4),
        }

    write_json_atomic(run_dir / "noise_floor.json", report)
    return report


def _print_report(report: dict) -> None:
    print(f"\n{'=' * 68}\nNO-OP CONTROL — {report['run_id']}\n{'=' * 68}")
    print(f"model {report['model']}  |  {report['elapsed_seconds']}s")
    cost = report["cost"]
    print(
        f"{cost['n_samples']} samples, "
        f"{cost['completion_tokens'] / 1000:.1f}K completion tokens, "
        f"truncation {cost['truncation_rate']:.1%}"
    )
    if cost["truncation_rate"] > 0.1:
        # A truncated completion has no \boxed{} answer and grades as incorrect, so a
        # high rate depresses accuracy for formatting reasons and inflates apparent
        # corruption. Raise --max-tokens before trusting anything below.
        print(
            f"  ** WARNING: {cost['truncation_rate']:.0%} of completions hit the token "
            "cap; raise --max-tokens before trusting these numbers."
        )

    for mode in (MODE_SAMPLED, MODE_GREEDY):
        block = report[mode]
        print(f"\n[{mode}]  band {block['band']}")
        print(f"  accuracy  t0 {block['accuracy_first']:.3f} -> tT {block['accuracy_last']:.3f}")
        print(
            f"  NOISE FLOOR: learned {block['apparent_learned']}, "
            f"corrupted {block['apparent_corrupted']}, "
            f"any change {block['apparent_any_change']} "
            f"({block['noise_rate']:.1%} of problems)"
        )
        nonzero = {k: v for k, v in block["label_counts"].items() if v}
        print(f"  labels: {nonzero}")

    sampled = report[MODE_SAMPLED]
    verdict = (
        "PASS — frozen model shows no net transitions"
        if sampled["apparent_learned"] == sampled["apparent_corrupted"] == 0
        else "floor is non-zero: any method must clear these counts to claim an effect"
    )
    print(f"\n{verdict}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=LOCAL_PILOT_MODEL)
    parser.add_argument("--n-problems", type=int, default=20)
    parser.add_argument("--k", type=int, default=16, help="16 is the minimum useful k")
    parser.add_argument("--n-checkpoints", type=int, default=3)
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=768,
        help="too low and completions truncate before \\boxed{}, which the grader "
        "scores as incorrect and the ledger misreads as corruption",
    )
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--batch-size", type=int, default=48, help="local: sequences in flight")
    parser.add_argument("--backend", choices=("local", "tinker"), default="local")
    parser.add_argument("--benchmark", choices=("math500", "aime", "hardband", "hardband-l"), default="math500")
    parser.add_argument(
        "--max-inflight", type=int, default=32, help="tinker: concurrent requests"
    )
    args = parser.parse_args()

    _print_report(
        run_noop(
            args.model,
            n_problems=args.n_problems,
            k=args.k,
            n_checkpoints=args.n_checkpoints,
            max_tokens=args.max_tokens,
            temperature=args.temperature,
            batch_size=args.batch_size,
            backend=args.backend,
            max_inflight=args.max_inflight,
            benchmark=args.benchmark,
        )
    )


if __name__ == "__main__":
    main()
