"""TTRL as reinforcement learning — the arm the audit was missing.

The arm this project calls "TTRL" (`methods/ttrl.py`) forms a majority vote and then runs
cross-entropy SFT on the rationales that agree with it. That is rejection-sampling SFT
with a self-generated filter, not the method Zuo et al. describe: theirs is RL with the
majority vote supplying the *reward*. Both arms of the original audit were therefore the
same algorithm under two filters, which is a weaker claim than "two method families" and
is the reason this file exists.

The difference is not cosmetic. Under SFT the samples that disagree with the vote are
discarded and exert no force; under a group-relative policy gradient they are pushed
*down* relative to the group mean. Whether that changes what self-evolution does to the
problems it already solves is exactly the sort of thing a corruption ledger should be able
to answer, so this arm is run on the difficulty-band subsample as well as on AIME.

Everything else is held fixed against `methods/ttrl.py`: same backbone, same rank-32 LoRA,
same stream, same vote (8 samples, pooled by mathematical equivalence), same evaluation.
Only the update rule changes.

    python -m ledger.methods.ttrl_rl --benchmark aime --stream math-train-hard \
        --eval-problems 60 --k 128 --max-tokens 8192 --run-id ttrl-rl-aime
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
from ..grading.verify import answers_equivalent, extract_answer
from ..ledger import build_ledger
from ..records import MODE_GREEDY, MODE_SAMPLED, RecordWriter, write_json_atomic
from .ttrl import majority_vote


@dataclass(slots=True)
class RlRound:
    """What one policy-gradient round did, and how honest its reward was."""

    checkpoint_t: int
    n_problems: int
    n_with_majority: int
    n_groups_trained: int  # groups with any reward spread; the rest carry no gradient
    n_rollouts: int
    n_rewarded: int
    n_vote_correct: int  # diagnostic only — never enters the reward
    mean_vote_share: float
    mean_reward: float

    @property
    def agreement_with_truth(self) -> float:
        return self.n_vote_correct / self.n_with_majority if self.n_with_majority else 0.0


@dataclass(slots=True)
class RlConfig:
    n_rounds: int = 3
    problems_per_round: int = 256
    rollouts_per_problem: int = 8  # the vote and the RL group are the same samples
    min_vote_share: float = 0.25
    temperature: float = 1.0
    max_tokens: int = 2_048
    learning_rate: float = 1e-4
    epochs: int = 1  # on-policy: the rollouts are stale after one pass
    batch_size: int = 8
    rounds: list[RlRound] = field(default_factory=list)


def collect_rollouts(generator, problems: Sequence[Problem], config: RlConfig):
    """Sample a group per problem, vote, and reward agreement with the vote.

    Returns (groups, round statistics), where a group is the list of
    (prompt, tokens, logprobs, reward) tuples the trainer consumes.
    """
    prompts = [build_prompt(p) for p in problems]
    batches = generator.generate(
        prompts,
        n=config.rollouts_per_problem,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )

    groups: list[list[tuple[str, list[int], list[float], float]]] = []
    n_with_majority = n_vote_correct = n_rollouts = n_rewarded = 0
    shares: list[float] = []

    for problem, prompt, generations in zip(problems, prompts, batches):
        usable = [g for g in generations if g.tokens and g.logprobs]
        if not usable:
            continue
        label, share = majority_vote([g.text for g in usable])
        if label is None or share < config.min_vote_share:
            continue

        n_with_majority += 1
        shares.append(share)
        if answers_equivalent(label, problem.answer):
            n_vote_correct += 1

        group = []
        for generation in usable:
            answer, _ = extract_answer(generation.text)
            reward = float(answer is not None and answers_equivalent(answer, label))
            group.append((prompt, generation.tokens, generation.logprobs, reward))
            n_rollouts += 1
            n_rewarded += int(reward)
        groups.append(group)

    spread = sum(1 for g in groups if len({r[3] for r in g}) > 1)
    return groups, RlRound(
        checkpoint_t=-1,
        n_problems=len(problems),
        n_with_majority=n_with_majority,
        n_groups_trained=spread,
        n_rollouts=n_rollouts,
        n_rewarded=n_rewarded,
        n_vote_correct=n_vote_correct,
        mean_vote_share=round(sum(shares) / len(shares), 4) if shares else 0.0,
        mean_reward=round(n_rewarded / n_rollouts, 4) if n_rollouts else 0.0,
    )


def run_ttrl_rl_audit(
    model: str = WORKHORSE_MODEL,
    *,
    config: RlConfig | None = None,
    eval_config: EvalConfig | None = None,
    n_eval_problems: int = 60,
    max_inflight: int = 64,
    run_id: str | None = None,
    lora_rank: int = 32,
    seed: int | None = None,
    resume: bool = True,
    benchmark: str = "aime",
    stream: str = "math-train-hard",
) -> dict:
    """Same audit shape as every other arm, so the ledger is directly comparable."""
    from ..backends.tinker_trainer import TinkerTrainer

    config = config or RlConfig()
    eval_config = eval_config or EvalConfig(model=model, n_problems=n_eval_problems)
    run_id = run_id or f"ttrl-rl-{model.split('/')[-1]}-r{config.n_rounds}k{eval_config.k}"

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
    print(f"[{run_id}] {spec.description}  update=policy-gradient")
    if spec.stream_is_eval:
        print(f"[{run_id}] NOTE: stream IS the evaluation set (unlabelled)")

    trainer = TinkerTrainer(
        model, rank=lora_rank, seed=seed, learning_rate=config.learning_rate
    )
    started_round = 0
    if resume_state.get("train_state"):
        trainer.load_training_state(resume_state["train_state"])
        started_round = int(resume_state.get("last_round", 0))
        print(f"[{run_id}] trainer restored to end of round {started_round}")

    started = time.time()
    rounds: list[RlRound] = []

    with RecordWriter(records_path) as writer:
        generator = trainer.base_sampler(max_inflight=max_inflight)
        print("[t=0] evaluating base model ...", flush=True)
        evaluate_checkpoint(
            generator, eval_problems, run_id=run_id, method="ttrl-rl", checkpoint_t=0,
            config=eval_config, writer=writer, chunk_size=max_inflight,
            done=done, progress=False,
        )

        for t in range(1, config.n_rounds + 1):
            if t <= started_round:
                continue
            batch = stream_problems[
                (t - 1) * config.problems_per_round : t * config.problems_per_round
            ]
            print(f"[t={t}] sampling {config.rollouts_per_problem} rollouts over "
                  f"{len(batch)} problems ...", flush=True)
            # Rollouts must carry their tokens and sampling logprobs; evaluation does not,
            # so the flag is set on the sampler rather than at construction.
            generator.return_tokens = True
            groups, round_stats = collect_rollouts(generator, batch, config)
            generator.return_tokens = False
            round_stats.checkpoint_t = t

            if groups:
                stats = trainer.train_rl(
                    groups, batch_size=config.batch_size, epochs=config.epochs
                )
                print(
                    f"[t={t}] {round_stats.n_with_majority} majorities "
                    f"(share {round_stats.mean_vote_share:.2f}, "
                    f"{round_stats.agreement_with_truth:.1%} actually correct), "
                    f"{round_stats.n_groups_trained} groups with reward spread — "
                    f"{stats.n_examples} rollouts, {stats.n_steps} steps, "
                    f"loss {stats.mean_loss}",
                    flush=True,
                )
            else:
                print(f"[t={t}] no group cleared the vote threshold")

            checkpoint = trainer.save_checkpoint(t, name=f"{run_id}-t{t}")
            generator = trainer.sampler_for(checkpoint, max_inflight=max_inflight)
            rounds.append(round_stats)

            train_state = trainer.save_training_state(f"{run_id}-state-t{t}")
            write_json_atomic(
                state_path,
                {
                    "last_round": t,
                    "train_state": train_state,
                    "checkpoints": {str(c.step): c.path for c in trainer.checkpoints},
                },
            )

            print(f"[t={t}] evaluating ...", flush=True)
            evaluate_checkpoint(
                generator, eval_problems, run_id=run_id, method="ttrl-rl", checkpoint_t=t,
                config=eval_config, writer=writer, chunk_size=max_inflight,
                done=done, progress=False,
            )

    report = {
        "run_id": run_id,
        "model": model,
        "update": "importance_sampling (group-centred advantages)",
        "config": asdict(config),
        "n_eval_problems": len(eval_problems),
        "elapsed_seconds": round(time.time() - started, 1),
        "cost": actual_cost(records_path),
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
    print(f"\n{'=' * 72}\nTTRL-RL AUDIT — {report['run_id']}\n{'=' * 72}")
    print(f"{report['model']}  |  {report['n_eval_problems']} problems  |  "
          f"{report['elapsed_seconds'] / 60:.1f} min  |  ${report['cost']['usd']:.2f}")
    print("\nrounds (policy gradient on majority-vote reward):")
    for r in report["rounds"]:
        print(f"  t={r['checkpoint_t']}  {r['n_with_majority']}/{r['n_problems']} majorities, "
              f"share {r['mean_vote_share']:.2f}, mean reward {r['mean_reward']:.2f}, "
              f"{r['n_groups_trained']} groups trained")
    for mode in (MODE_SAMPLED, MODE_GREEDY):
        block = report[mode]
        print(f"\n[{mode}]")
        print(f"  accuracy    {block['accuracy_first']:.3f} -> {block['accuracy_last']:.3f}")
        print(f"  learned     {block['learned']}   corrupted {block['corrupted']}   "
              f"net {block['net_learned']:+d}")
        print(f"  expansion   {block['expanded_at_k']}/{block['base_unsolvable_at_k']}")


def main() -> None:
    import argparse

    from ..evaluate import estimate_cost

    p = argparse.ArgumentParser(description="Run the RL TTRL audit on Tinker.")
    p.add_argument("--model", default=WORKHORSE_MODEL)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--eval-problems", type=int, default=60)
    p.add_argument("--k", type=int, default=128)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--problems-per-round", type=int, default=256)
    p.add_argument("--rollouts", type=int, default=8)
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--max-inflight", type=int, default=64)
    p.add_argument("--lora-rank", type=int, default=32)
    p.add_argument("--benchmark",
                   choices=("math500", "aime", "hardband", "hardband-l"), default="aime")
    p.add_argument("--stream", choices=("math-train", "math-train-hard", "self"),
                   default="math-train-hard")
    p.add_argument("--seed", type=int)
    p.add_argument("--run-id")
    p.add_argument("--estimate-only", action="store_true")
    p.add_argument("--approved", action="store_true",
                   help="explicit approval for a run above the $300 threshold (rule 3b)")
    args = p.parse_args()

    eval_config = EvalConfig(
        model=args.model, k=args.k, max_tokens=args.max_tokens, n_problems=args.eval_problems
    )
    estimate = estimate_cost(
        eval_config, n_checkpoints=args.rounds + 1, n_problems=args.eval_problems,
        benchmark=args.benchmark,
    )
    print(estimate.summary())
    if args.estimate_only:
        return
    if estimate.needs_approval and not args.approved:
        raise SystemExit("Exceeds the $300 threshold — approve first.")

    config = RlConfig(
        n_rounds=args.rounds,
        problems_per_round=args.problems_per_round,
        rollouts_per_problem=args.rollouts,
        max_tokens=args.max_tokens,
        epochs=args.epochs,
    )
    print_audit(
        run_ttrl_rl_audit(
            args.model, config=config, eval_config=eval_config,
            n_eval_problems=args.eval_problems, max_inflight=args.max_inflight,
            run_id=args.run_id, lora_rank=args.lora_rank, benchmark=args.benchmark,
            stream=args.stream, seed=args.seed,
        )
    )


if __name__ == "__main__":
    main()
