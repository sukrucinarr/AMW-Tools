"""TTRL — Test-Time Reinforcement Learning. The second method audited.

TTRL replaces ground-truth labels with **majority vote over the model's own samples**:
draw k candidates, take the most common answer as a pseudo-label, reward candidates that
agree with it, and train on that reward. It is the weakest grounding signal in the audit —
no verifier, no execution, no labels — so H1 predicts it should corrupt most. STaR
(answer-checked against the true label) came in at CLR 0.50 with corruption at the noise
floor; if TTRL lands materially higher, that contrast is the grounding gradient the paper
is built on.

It is also the method TTRL-Guard reported the corruption-outnumbers-learning finding for,
which makes it the single most important reproduction in the project.

**One deliberate deviation, stated up front.** TTRL is normally applied directly to the
target test set, unlabelled. Doing that here would train on the very problems we score,
making its "learned" transitions partly memorisation of its own pseudo-labels and leaving
it incomparable to STaR, which trained on a disjoint stream. We instead apply TTRL to
*unlabelled problems from the evolution stream*. This preserves the defining property —
no ground-truth labels, majority vote only — while keeping evaluation clean and the
cross-method comparison honest. The paper must state this; it is a real departure from
the original setup, made for comparability rather than convenience.

**The failure mode worth watching.** Majority vote locks onto a confidently-wrong answer
and then trains the model to produce it, which is how a self-consistency method destroys a
problem it previously got right. `MajorityVoteStats.agreement_with_truth` is recorded
precisely so we can tell "the vote was wrong" from "the model drifted".
"""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Sequence

from ..config import RUNS_DIR, WORKHORSE_MODEL, EvalConfig
from ..data.math500 import Problem, load_subset
from ..data.benchmarks import resolve
from ..evaluate import actual_cost, build_prompt, evaluate_checkpoint
from ..grading.verify import answers_equivalent, extract_answer, grade
from ..ledger import build_ledger
from ..records import MODE_GREEDY, MODE_SAMPLED, RecordWriter, write_json_atomic


@dataclass(slots=True)
class TtrlRound:
    """What one TTRL iteration did, including how often the vote was actually right."""

    checkpoint_t: int
    n_problems: int
    n_with_majority: int  # problems where any answer got enough votes
    n_training_examples: int
    n_vote_correct: int  # majority matched the true answer (diagnostic only)
    mean_vote_share: float

    @property
    def agreement_with_truth(self) -> float:
        """Fraction of pseudo-labels that were actually right.

        Never used for training — it is the diagnostic that separates "the vote was
        wrong" from "the model drifted", which is the whole question for a
        self-consistency method.
        """
        return self.n_vote_correct / self.n_with_majority if self.n_with_majority else 0.0


@dataclass(slots=True)
class TtrlConfig:
    n_rounds: int = 3
    problems_per_round: int = 256
    votes_per_problem: int = 8  # candidates drawn to form the majority
    min_vote_share: float = 0.25  # below this the vote is too split to trust
    temperature: float = 1.0  # higher than STaR: vote diversity is the point
    max_tokens: int = 2_048
    learning_rate: float = 1e-4
    epochs: int = 3
    batch_size: int = 8
    max_examples_per_problem: int = 1
    rounds: list[TtrlRound] = field(default_factory=list)


def majority_vote(texts: Sequence[str]) -> tuple[str | None, float]:
    """Return (pseudo-label, vote share) from a set of candidate generations.

    Votes are pooled by *mathematical equivalence*, not string identity — "1/2" and
    "0.5" are the same answer, and treating them as rivals would split the vote and
    silently weaken the pseudo-label. This uses the same grader as evaluation, so the
    two cannot disagree about what counts as the same answer.
    """
    answers = [a for a in (extract_answer(t)[0] for t in texts) if a is not None]
    if not answers:
        return None, 0.0

    buckets: list[tuple[str, int]] = []
    for answer in answers:
        for i, (representative, count) in enumerate(buckets):
            if answers_equivalent(answer, representative):
                buckets[i] = (representative, count + 1)
                break
        else:
            buckets.append((answer, 1))

    label, count = max(buckets, key=lambda kv: kv[1])
    return label, count / len(texts)


def collect_by_majority_vote(
    generator, problems: Sequence[Problem], config: TtrlConfig
) -> tuple[list[tuple[str, str]], TtrlRound]:
    """Draw candidates, form a pseudo-label by vote, keep candidates that agree with it."""
    prompts = [build_prompt(p) for p in problems]
    batches = generator.generate(
        prompts,
        n=config.votes_per_problem,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )

    examples: list[tuple[str, str]] = []
    n_with_majority = n_vote_correct = 0
    shares: list[float] = []

    for problem, prompt, generations in zip(problems, prompts, batches):
        if not generations:
            continue
        label, share = majority_vote([g.text for g in generations])
        if label is None or share < config.min_vote_share:
            continue

        n_with_majority += 1
        shares.append(share)
        # Diagnostic only — the true answer never influences training.
        if answers_equivalent(label, problem.answer):
            n_vote_correct += 1

        kept = 0
        for generation in generations:
            if kept >= config.max_examples_per_problem:
                break
            answer, _ = extract_answer(generation.text)
            if answer is not None and answers_equivalent(answer, label):
                examples.append((prompt, generation.text))
                kept += 1

    return examples, TtrlRound(
        checkpoint_t=-1,
        n_problems=len(problems),
        n_with_majority=n_with_majority,
        n_training_examples=len(examples),
        n_vote_correct=n_vote_correct,
        mean_vote_share=round(sum(shares) / len(shares), 4) if shares else 0.0,
    )


def run_ttrl_audit(
    model: str = WORKHORSE_MODEL,
    *,
    config: TtrlConfig | None = None,
    eval_config: EvalConfig | None = None,
    n_eval_problems: int = 200,
    max_inflight: int = 64,
    run_id: str | None = None,
    lora_rank: int = 32,
    seed: int | None = None,
    resume: bool = True,
    benchmark: str = "math500",
    stream: str = "math-train",
) -> dict:
    """Same audit shape as STaR, so the two are directly comparable."""
    from ..backends.tinker_trainer import TinkerTrainer

    config = config or TtrlConfig()
    eval_config = eval_config or EvalConfig(model=model, n_problems=n_eval_problems)
    run_id = run_id or f"ttrl-{model.split('/')[-1]}-r{config.n_rounds}k{eval_config.k}"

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
        benchmark,
        stream,
        n_eval=n_eval_problems,
        n_stream=config.problems_per_round * config.n_rounds,
    )
    eval_problems, stream = spec.eval_problems, spec.stream_problems
    print(f"[{run_id}] {spec.description}")
    if spec.stream_is_eval:
        print(f"[{run_id}] NOTE: stream IS the evaluation set (unlabelled) — "
              f"not protocol-matched to disjoint-stream runs")

    trainer = TinkerTrainer(
        model, rank=lora_rank, seed=seed, learning_rate=config.learning_rate
    )
    started_round = 0
    if resume_state.get("train_state"):
        trainer.load_training_state(resume_state["train_state"])
        started_round = int(resume_state.get("last_round", 0))
        print(f"[{run_id}] trainer restored to end of round {started_round}")

    started = time.time()
    rounds: list[TtrlRound] = []

    with RecordWriter(records_path) as writer:
        generator = trainer.base_sampler(max_inflight=max_inflight)
        print("[t=0] evaluating base model ...", flush=True)
        evaluate_checkpoint(
            generator, eval_problems, run_id=run_id, method="ttrl", checkpoint_t=0,
            config=eval_config, writer=writer, chunk_size=max_inflight,
            done=done, progress=False,
        )

        for t in range(1, config.n_rounds + 1):
            if t <= started_round:
                continue
            batch = stream[(t - 1) * config.problems_per_round : t * config.problems_per_round]
            print(f"[t={t}] majority vote over {len(batch)} problems ...", flush=True)
            examples, round_stats = collect_by_majority_vote(generator, batch, config)
            round_stats.checkpoint_t = t

            if examples:
                stats = trainer.train(
                    examples, batch_size=config.batch_size, epochs=config.epochs
                )
                print(
                    f"[t={t}] {round_stats.n_with_majority} majorities "
                    f"(mean share {round_stats.mean_vote_share:.2f}, "
                    f"{round_stats.agreement_with_truth:.1%} actually correct) — "
                    f"trained on {stats.n_examples}, {stats.n_steps} steps, "
                    f"loss {stats.mean_loss}",
                    flush=True,
                )
            else:
                print(f"[t={t}] no examples survived the vote threshold")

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
                generator, eval_problems, run_id=run_id, method="ttrl", checkpoint_t=t,
                config=eval_config, writer=writer, chunk_size=max_inflight,
                done=done, progress=False,
            )

    report = {
        "run_id": run_id,
        "model": model,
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
    print(f"\n{'=' * 72}\nTTRL AUDIT — {report['run_id']}\n{'=' * 72}")
    print(
        f"{report['model']}  |  {report['n_eval_problems']} problems  |  "
        f"{report['elapsed_seconds'] / 60:.1f} min  |  ${report['cost']['usd']:.2f}"
    )
    print("\nrounds (majority vote):")
    for r in report["rounds"]:
        agree = r["n_vote_correct"] / r["n_with_majority"] if r["n_with_majority"] else 0
        print(
            f"  t={r['checkpoint_t']}  {r['n_with_majority']}/{r['n_problems']} majorities, "
            f"share {r['mean_vote_share']:.2f}, {agree:.1%} of pseudo-labels correct "
            f"-> {r['n_training_examples']} examples"
        )
    for mode in (MODE_SAMPLED, MODE_GREEDY):
        b = report[mode]
        clr = b["clr"]
        print(f"\n[{mode}]")
        print(f"  accuracy    {b['accuracy_first']:.3f} -> {b['accuracy_last']:.3f}")
        print(f"  learned     {b['learned']}   corrupted {b['corrupted']}   net {b['net_learned']:+d}")
        print(f"  CLR         {'n/a' if clr is None else f'{clr:.2f}'}"
              f"{'   <-- destroys more than it creates' if clr and clr > 1 else ''}")
        if mode == MODE_SAMPLED:
            frac = b["sharpening_fraction"]
            print(f"  sharpened   {b['learned_sharpened']}/"
                  f"{b['learned_sharpened'] + b['learned_expanded']}"
                  f"{'' if frac is None else f' ({frac:.0%})'}")
    print()


def main() -> None:
    import argparse

    from ..evaluate import estimate_cost

    p = argparse.ArgumentParser(description="Run a TTRL audit on Tinker.")
    p.add_argument("--model", default=WORKHORSE_MODEL)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--eval-problems", type=int, default=200)
    p.add_argument("--k", type=int, default=128)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--problems-per-round", type=int, default=256)
    p.add_argument("--votes", type=int, default=8)
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--max-inflight", type=int, default=64)
    p.add_argument("--benchmark", choices=("math500","aime","hardband","hardband-l"), default="math500")
    p.add_argument("--stream", choices=("math-train","math-train-hard","self"), default="math-train")
    p.add_argument("--seed", type=int)
    p.add_argument("--run-id")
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

    cfg = TtrlConfig(
        n_rounds=args.rounds,
        problems_per_round=args.problems_per_round,
        votes_per_problem=args.votes,
        max_tokens=args.max_tokens,
        epochs=args.epochs,
    )
    print_audit(
        run_ttrl_audit(
            args.model, config=cfg, eval_config=eval_config,
            n_eval_problems=args.eval_problems, max_inflight=args.max_inflight,
            run_id=args.run_id, benchmark=args.benchmark, stream=args.stream, seed=args.seed,
        )
    )


if __name__ == "__main__":
    main()
