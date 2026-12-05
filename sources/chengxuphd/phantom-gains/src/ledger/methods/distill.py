"""Distillation — the **positive control**, and the third arm of the deep comparison.

Every self-evolution arm so far reports **100% sharpening**: every problem newly solved at
pass@1 was already reachable by the base model at pass@k. Zero genuine expansion, on three
benchmarks and two methods.

That is the project's thesis — but stated alone it has an obvious hole: is our Expansion
Rate capable of being non-zero at all, or is the metric simply broken? Without an arm in
which real expansion must occur there is no upper reference for what it looks like, and
the measurement carries no weight.

Distillation supplies that reference. A **stronger teacher** generates solutions, the
student trains on them, and the student is scored on the same frozen problems with the
same ledger. Knowledge genuinely external to the student enters the weights, so if
expansion is measurable at all, it must appear here.

The control cuts both ways, which is what makes it worth its cost:

- **Distillation expands, self-evolution does not** → the metric works, and the
  consolidation finding is a real property of self-evolution rather than an artifact.
- **Distillation also shows 100% sharpening** → our Expansion Rate cannot detect expansion
  under any condition, and every expansion claim in the paper has to be withdrawn.

It is deliberately *not* a self-evolution method: it has an external information source
and is included precisely because of that asymmetry.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Sequence

from ..config import RUNS_DIR, WORKHORSE_MODEL, EvalConfig
from ..data.benchmarks import resolve
from ..data.math500 import Problem
from ..evaluate import actual_cost, build_prompt, evaluate_checkpoint
from ..grading.verify import grade
from ..ledger import build_ledger
from ..records import MODE_GREEDY, MODE_SAMPLED, RecordWriter, write_json_atomic

# Cheap relative to its strength: gpt-oss-120b samples at $0.84/M against Qwen3.5-397B's
# $7.50/M, and is far stronger than the Qwen3-8B student either way.
DEFAULT_TEACHER = "openai/gpt-oss-120b"


@dataclass(slots=True)
class DistillRound:
    checkpoint_t: int
    n_problems: int
    n_teacher_correct: int
    n_training_examples: int
    teacher_cost_usd: float

    @property
    def teacher_accuracy(self) -> float:
        return self.n_teacher_correct / self.n_problems if self.n_problems else 0.0


@dataclass(slots=True)
class DistillConfig:
    n_rounds: int = 3
    problems_per_round: int = 256
    samples_per_problem: int = 4
    temperature: float = 0.7
    max_tokens: int = 2_048
    learning_rate: float = 1e-4
    epochs: int = 3
    batch_size: int = 8
    max_examples_per_problem: int = 1
    filter_by_correctness: bool = True  # keep only teacher solutions that are right
    rounds: list[DistillRound] = field(default_factory=list)


def collect_teacher_solutions(
    teacher, problems: Sequence[Problem], config: DistillConfig
) -> tuple[list[tuple[str, str]], DistillRound]:
    """Sample from the teacher and keep correct solutions as training targets.

    Filtering by correctness mirrors STaR's acceptance rule exactly, so the *only*
    difference between the two arms is who produced the solution — the student itself, or
    a stronger external model. That isolates "external knowledge" as the single variable.
    """
    prompts = [build_prompt(p) for p in problems]
    batches = teacher.generate(
        prompts,
        n=config.samples_per_problem,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )

    examples: list[tuple[str, str]] = []
    n_correct = 0
    cost = 0.0
    for problem, prompt, generations in zip(problems, prompts, batches):
        cost += sum(g.cost_usd for g in generations)
        kept = 0
        for generation in generations:
            if kept >= config.max_examples_per_problem:
                break
            if not config.filter_by_correctness or grade(generation.text, problem.answer).correct:
                examples.append((prompt, generation.text))
                kept += 1
        n_correct += int(kept > 0)

    return examples, DistillRound(
        checkpoint_t=-1,
        n_problems=len(problems),
        n_teacher_correct=n_correct,
        n_training_examples=len(examples),
        teacher_cost_usd=round(cost, 4),
    )


def run_distill_audit(
    model: str = WORKHORSE_MODEL,
    *,
    teacher_model: str = DEFAULT_TEACHER,
    config: DistillConfig | None = None,
    eval_config: EvalConfig | None = None,
    n_eval_problems: int = 200,
    max_inflight: int = 64,
    run_id: str | None = None,
    lora_rank: int = 32,
    resume: bool = True,
    benchmark: str = "math500",
    stream: str = "math-train",
    seed: int | None = None,
) -> dict:
    """Identical audit shape to STaR and TTRL — only the solution source differs."""
    from ..backends.tinker_trainer import TinkerTrainer

    config = config or DistillConfig()
    eval_config = eval_config or EvalConfig(model=model, n_problems=n_eval_problems)
    run_id = run_id or f"distill-{model.split('/')[-1]}-r{config.n_rounds}k{eval_config.k}"

    run_dir = RUNS_DIR / run_id
    records_path = run_dir / "records.jsonl"
    state_path = run_dir / "state.json"

    done: set = set()
    resume_state: dict = {}
    if resume and records_path.exists():
        from ..evaluate import completed_units

        done = completed_units(records_path)
        if state_path.exists():
            resume_state = json.loads(state_path.read_text(encoding="utf-8"))
        print(f"[{run_id}] resuming — checkpoints on disk: {sorted({t for t, _, _ in done})}")
    elif records_path.exists():
        records_path.unlink()

    spec = resolve(
        benchmark, stream, n_eval=n_eval_problems,
        n_stream=config.problems_per_round * config.n_rounds,
    )
    eval_problems, stream_problems = spec.eval_problems, spec.stream_problems
    print(f"[{run_id}] {spec.description}  teacher={teacher_model}")

    trainer = TinkerTrainer(
        model, rank=lora_rank, seed=seed, learning_rate=config.learning_rate
    )
    # The teacher is sampled through a zero-LoRA adapter for the same reason as the
    # student's t=0: base-model sampling was broken service-side, and an adapter
    # saved before any optimizer step is numerically the base model.
    teacher = TinkerTrainer(teacher_model, rank=8).base_sampler(max_inflight=max_inflight)

    started_round = 0
    if resume_state.get("train_state"):
        trainer.load_training_state(resume_state["train_state"])
        started_round = int(resume_state.get("last_round", 0))
        print(f"[{run_id}] trainer restored to end of round {started_round}")

    started = time.time()
    rounds: list[DistillRound] = []

    with RecordWriter(records_path) as writer:
        generator = trainer.base_sampler(max_inflight=max_inflight)
        print("[t=0] evaluating base model ...", flush=True)
        evaluate_checkpoint(
            generator, eval_problems, run_id=run_id, method="distill", checkpoint_t=0,
            config=eval_config, writer=writer, chunk_size=max_inflight,
            done=done, progress=False,
        )

        for t in range(1, config.n_rounds + 1):
            if t <= started_round:
                continue
            batch = stream_problems[
                (t - 1) * config.problems_per_round : t * config.problems_per_round
            ]
            print(f"[t={t}] sampling teacher on {len(batch)} problems ...", flush=True)
            examples, round_stats = collect_teacher_solutions(teacher, batch, config)
            round_stats.checkpoint_t = t

            if examples:
                stats = trainer.train(
                    examples, batch_size=config.batch_size, epochs=config.epochs
                )
                print(
                    f"[t={t}] teacher solved {round_stats.teacher_accuracy:.1%} — "
                    f"trained on {stats.n_examples}, {stats.n_steps} steps, "
                    f"loss {stats.mean_loss} (teacher ${round_stats.teacher_cost_usd:.2f})",
                    flush=True,
                )
            else:
                print(f"[t={t}] teacher produced no usable solutions")

            checkpoint = trainer.save_checkpoint(t, name=f"{run_id}-t{t}")
            generator = trainer.sampler_for(checkpoint, max_inflight=max_inflight)
            rounds.append(round_stats)

            train_state = trainer.save_training_state(f"{run_id}-state-t{t}")
            write_json_atomic(state_path, {
                "last_round": t, "train_state": train_state,
                "checkpoints": {str(c.step): c.path for c in trainer.checkpoints},
            })

            print(f"[t={t}] evaluating ...", flush=True)
            evaluate_checkpoint(
                generator, eval_problems, run_id=run_id, method="distill", checkpoint_t=t,
                config=eval_config, writer=writer, chunk_size=max_inflight,
                done=done, progress=False,
            )

    report = {
        "run_id": run_id,
        "model": model,
        "teacher": teacher_model,
        "benchmark": spec.benchmark,
        "config": asdict(config),
        "n_eval_problems": len(eval_problems),
        "elapsed_seconds": round(time.time() - started, 1),
        "cost": actual_cost(records_path),
        "teacher_cost_usd": round(sum(r.teacher_cost_usd for r in rounds), 4),
        "rounds": [asdict(r) for r in rounds],
        "checkpoints": [{"step": c.step, "path": c.path} for c in trainer.checkpoints],
    }
    for mode in (MODE_SAMPLED, MODE_GREEDY):
        s = build_ledger(records_path, mode=mode)
        report[mode] = {
            "accuracy_first": round(s.accuracy_first, 4),
            "accuracy_last": round(s.accuracy_last, 4),
            "learned": s.learned_endpoint,
            "corrupted": s.corrupted_endpoint,
            "clr": s.clr,
            "net_learned": s.net_learned,
            "expansion_rate": s.expansion_rate,
            "base_unsolvable_at_k": s.base_unsolvable_at_k,
            "expanded_at_k": s.expanded_at_k,
            "learned_sharpened": s.learned_sharpened,
            "learned_expanded": s.learned_expanded,
            "sharpening_fraction": s.sharpening_fraction,
            "label_counts": s.label_counts,
        }
    write_json_atomic(run_dir / "audit.json", report)
    return report


def print_audit(report: dict) -> None:
    print(f"\n{'=' * 72}\nDISTILLATION CONTROL — {report['run_id']}\n{'=' * 72}")
    print(
        f"student {report['model']}  <-  teacher {report['teacher']}\n"
        f"{report['n_eval_problems']} problems  |  {report['elapsed_seconds'] / 60:.1f} min  |  "
        f"${report['cost']['usd']:.2f} + ${report['teacher_cost_usd']:.2f} teacher"
    )
    print("\nrounds:")
    for r in report["rounds"]:
        acc = r["n_teacher_correct"] / r["n_problems"] if r["n_problems"] else 0
        print(
            f"  t={r['checkpoint_t']}  teacher solved {acc:.1%} "
            f"-> {r['n_training_examples']} examples"
        )
    b = report[MODE_SAMPLED]
    clr = b["clr"]
    rate = b["expansion_rate"]
    frac = b["sharpening_fraction"]
    newly_solved = b["learned_sharpened"] + b["learned_expanded"]

    clr_text = "n/a" if clr is None else f"{clr:.2f}"
    rate_text = "n/a" if rate is None else f"{rate:.3f}"
    frac_text = "" if frac is None else f" ({frac:.0%})"

    print("\n[sampled]")
    print(f"  accuracy    {b['accuracy_first']:.3f} -> {b['accuracy_last']:.3f}")
    print(f"  learned     {b['learned']}   corrupted {b['corrupted']}   CLR {clr_text}")
    print(
        f"  sharpened   {b['learned_sharpened']}/{newly_solved}{frac_text}"
        "   <-- the control: expansion should appear here"
    )
    print(f"  expansion   {b['expanded_at_k']}/{b['base_unsolvable_at_k']} = {rate_text}")
    print()


def main() -> None:
    import argparse

    from ..evaluate import estimate_cost

    p = argparse.ArgumentParser(description="Run the distillation positive control.")
    p.add_argument("--model", default=WORKHORSE_MODEL)
    p.add_argument("--teacher", default=DEFAULT_TEACHER)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--eval-problems", type=int, default=200)
    p.add_argument("--k", type=int, default=128)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--problems-per-round", type=int, default=256)
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--max-inflight", type=int, default=64)
    p.add_argument("--benchmark", choices=("math500", "aime", "hardband", "hardband-l"),
                   default="math500")
    p.add_argument("--stream", choices=("math-train", "math-train-hard", "self"),
                   default="math-train")
    p.add_argument("--run-id")
    p.add_argument("--seed", type=int, help="training seed: LoRA init and data order")
    p.add_argument("--estimate-only", action="store_true")
    p.add_argument(
        "--approved",
        action="store_true",
        help="record explicit approval for a run above the $300 threshold (rule 3b). "
        "Deliberately a flag rather than an env var: approval should appear in the "
        "command that spent the money, and in the shell history that reproduces it.",
    )
    args = p.parse_args()

    eval_config = EvalConfig(
        model=args.model, k=args.k, max_tokens=args.max_tokens, n_problems=args.eval_problems
    )
    est = estimate_cost(eval_config, n_checkpoints=args.rounds + 1, n_problems=args.eval_problems,
        benchmark=args.benchmark)
    print(est.summary())
    if args.estimate_only:
        return
    if est.needs_approval and not args.approved:
        raise SystemExit("Exceeds the $300 threshold — get approval first.")
    if est.needs_approval:
        print(f"  APPROVED by operator — proceeding with a ${est.usd:,.2f} run.", flush=True)

    cfg = DistillConfig(
        n_rounds=args.rounds, problems_per_round=args.problems_per_round,
        max_tokens=args.max_tokens, epochs=args.epochs,
    )
    print_audit(
        run_distill_audit(
            args.model, teacher_model=args.teacher, config=cfg, eval_config=eval_config,
            n_eval_problems=args.eval_problems, max_inflight=args.max_inflight,
            run_id=args.run_id, benchmark=args.benchmark, stream=args.stream,
            seed=args.seed,
        )
    )


if __name__ == "__main__":
    main()
