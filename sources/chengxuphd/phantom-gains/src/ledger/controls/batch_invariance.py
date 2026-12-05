"""Does greedy decoding flip because of *batching*? (F1's mechanism, tested rather than asserted.)

F1 reports that a frozen model re-evaluated under a single greedy sample changes its
verdict on 6.7--18.9% of problems, and attributes this to non-determinism introduced when
requests are batched together at serving time. That attribution is borrowed from
\\citet{he2025nondeterminism}; this project never tested it, and an attribution carried over
untested is not evidence. An equally consistent explanation is that the hosted service
changed something between our two passes.

The test: sample the same problems greedily, twice, at two levels of client concurrency.
If batching is the mechanism, flips should be common when many requests are in flight
together and rare when they are issued one at a time. If flips persist at concurrency 1,
the cause lies deeper than our request pattern -- server-side batching across tenants, or
non-determinism in the kernel itself -- and F1 should be described as a property of
hosted inference rather than of our own batching.

Either outcome is worth having. Only the assertion is not.

    python -m ledger.controls.batch_invariance --n-problems 100
"""

from __future__ import annotations

import argparse
import json
import time

from ..config import RUNS_DIR, WORKHORSE_MODEL, EvalConfig
from ..data.benchmarks import load_benchmark
from ..evaluate import build_prompt
from ..grading.verify import grade
from ..records import MODE_GREEDY, RecordWriter, SampleRecord, write_json_atomic


def greedy_pass(
    generator, problems, max_tokens: int, *, writer=None, run_id: str = "",
    checkpoint_t: int = 0, model: str = "",
) -> dict[str, tuple[bool, str]]:
    """One greedy sample per problem: {problem_id: (correct, extracted answer)}.

    Writes one record per generation when given a writer. The refusal probe shipped
    without records once and its numbers could not be re-scored afterwards; that is not
    a mistake to repeat in the control written to settle exactly this question.
    """
    prompts = [build_prompt(p) for p in problems]
    batches = generator.generate(prompts, n=1, temperature=0.0, max_tokens=max_tokens)
    out = {}
    for problem, group in zip(problems, batches):
        if not group:
            continue
        generation = group[0]
        result = grade(generation.text, problem.answer)
        out[problem.problem_id] = (bool(result.correct), result.extracted or "")
        if writer is not None:
            writer.write(
                SampleRecord(
                    run_id=run_id,
                    method="batch-invariance",
                    checkpoint_t=checkpoint_t,
                    problem_id=problem.problem_id,
                    sample_idx=0,
                    mode=MODE_GREEDY,
                    correct=bool(result.correct),
                    extracted_answer=result.extracted,
                    raw_output=generation.text,
                    prompt_tokens=generation.prompt_tokens,
                    completion_tokens=generation.completion_tokens,
                    cost_usd=generation.cost_usd,
                    truncated=generation.truncated,
                    backend=f"tinker:{model}",
                    temperature=0.0,
                )
            )
    return out


def compare(a: dict, b: dict) -> dict:
    shared = sorted(set(a) & set(b))
    verdict_flips = [p for p in shared if a[p][0] != b[p][0]]
    answer_changes = [p for p in shared if a[p][1] != b[p][1]]
    return {
        "n_compared": len(shared),
        "verdict_flips": len(verdict_flips),
        "verdict_flip_rate": len(verdict_flips) / len(shared) if shared else 0.0,
        "answer_changes": len(answer_changes),
        "answer_change_rate": len(answer_changes) / len(shared) if shared else 0.0,
        "flipped_problems": verdict_flips[:20],
    }


def run(
    model: str = WORKHORSE_MODEL,
    *,
    n_problems: int = 100,
    benchmark: str = "math500",
    max_tokens: int = 2048,
    concurrencies: tuple[int, ...] = (64, 1),
    run_id: str = "batch-invariance",
) -> dict:
    from ..backends.tinker_trainer import TinkerTrainer

    problems = load_benchmark(benchmark, n=n_problems)
    trainer = TinkerTrainer(model, rank=8)

    report: dict = {"run_id": run_id, "model": model, "benchmark": benchmark,
                    "n_problems": len(problems), "max_tokens": max_tokens,
                    "temperature": 0.0, "conditions": {}}

    records_path = RUNS_DIR / run_id / "records.jsonl"
    if records_path.exists():
        records_path.unlink()  # a control is cheap; always measure it fresh

    with RecordWriter(records_path) as writer:
        for i, concurrency in enumerate(concurrencies):
            # A fresh sampler per condition, so the only thing varying is how many
            # requests are outstanding at once. Both passes within a condition use the
            # same sampler, exactly as an audit's two checkpoints would. Checkpoint index
            # encodes (condition, pass) so the records identify which is which.
            generator = trainer.base_sampler(max_inflight=concurrency)
            started = time.time()
            first = greedy_pass(generator, problems, max_tokens, writer=writer,
                                run_id=run_id, checkpoint_t=2 * i, model=model)
            second = greedy_pass(generator, problems, max_tokens, writer=writer,
                                 run_id=run_id, checkpoint_t=2 * i + 1, model=model)
            result = compare(first, second)
            result["elapsed_seconds"] = round(time.time() - started, 1)
            report["conditions"][str(concurrency)] = result
            print(f"  concurrency {concurrency:>3}: {result['verdict_flips']}/"
                  f"{result['n_compared']} verdicts flipped "
                  f"({result['verdict_flip_rate']:.1%}), "
                  f"{result['answer_changes']} answers changed, "
                  f"{result['elapsed_seconds']:.0f}s", flush=True)

    write_json_atomic(RUNS_DIR / run_id / "batch_invariance.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=WORKHORSE_MODEL)
    parser.add_argument("--n-problems", type=int, default=100)
    parser.add_argument("--benchmark", default="math500",
                        choices=("math500", "aime", "hardband", "hardband-l"))
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[64, 1])
    parser.add_argument("--run-id", default="batch-invariance")
    args = parser.parse_args()

    print(f"greedy batch-invariance test: {args.n_problems} problems, "
          f"two passes at each of {args.concurrency}")
    report = run(args.model, n_problems=args.n_problems, benchmark=args.benchmark,
                 max_tokens=args.max_tokens, concurrencies=tuple(args.concurrency),
                 run_id=args.run_id)
    print("\n" + json.dumps({k: {kk: vv for kk, vv in v.items()
                                 if kk != "flipped_problems"}
                             for k, v in report["conditions"].items()}, indent=1))


if __name__ == "__main__":
    main()
