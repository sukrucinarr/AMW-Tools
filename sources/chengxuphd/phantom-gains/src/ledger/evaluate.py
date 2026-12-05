"""Pass@k evaluation: draw samples, grade them, append records. Nothing else.

Deliberately thin. It knows how to ask a `Generator` for k completions and how to write
them down; it does not compute accuracy, transitions, or CLR. Those are `ledger.py`'s
job, derived post-hoc from the records this writes, so that an expensive sweep never has
to be repeated because an analysis choice changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .backends.base import Generator
from .config import (
    LARGE_CALL_THRESHOLD_USD,
    TINKER_PRICING,
    EvalConfig,
    ModelPricing,
)
from .data.math500 import Problem
from .grading.verify import grade
from .records import MODE_GREEDY, MODE_SAMPLED, RecordWriter, SampleRecord

# Measured mean completion length per benchmark. Harder problems produce longer
# reasoning, and the difference is large enough to matter for the approval gate: a
# hard-band arm costs $449, not the $257 a MATH-500 figure would predict. Using one
# global default meant `needs_approval` could stay silent on a run well over the
# $300 threshold — the guard would have failed exactly when it was needed.
MEAN_COMPLETION_TOKENS = {
    "math500": 713,    # F15, 1,600 samples
    "hardband": 1_247,  # F44, measured on the 1,163-problem band
    "hardband-l": 1_247,
    "aime": 2_776,     # F34, at the 8192 cap
}
DEFAULT_COMPLETION_TOKENS = 1_247  # pessimistic of the three, for unknown benchmarks


PROMPT_TEMPLATE = (
    "Solve the following math problem. Reason step by step, then give your final "
    "answer inside \\boxed{{}}.\n\nProblem: {problem}\n\nSolution:"
)


def build_prompt(problem: Problem) -> str:
    return PROMPT_TEMPLATE.format(problem=problem.problem)


@dataclass(slots=True)
class CostEstimate:
    """Projected spend for a sweep, in the shape the study's spend policy asks us to disclose."""

    model: str
    n_problems: int
    n_checkpoints: int
    samples_per_problem: int
    prompt_tokens: int
    completion_tokens: int
    usd: float
    assumptions: dict[str, float] = field(default_factory=dict)

    @property
    def needs_approval(self) -> bool:
        return self.usd > LARGE_CALL_THRESHOLD_USD

    def summary(self, remaining_budget: float | None = None) -> str:
        lines = [
            f"Projected cost: ${self.usd:,.2f}  ({self.model})",
            f"  {self.n_problems} problems x {self.samples_per_problem} samples "
            f"x {self.n_checkpoints} checkpoints",
            f"  ~{self.prompt_tokens / 1e6:.1f}M prefill + "
            f"{self.completion_tokens / 1e6:.1f}M sample tokens",
        ]
        if remaining_budget is not None:
            lines.append(f"  Budget remaining after run: ${remaining_budget - self.usd:,.2f}")
        if self.needs_approval:
            lines.append(
                f"  ** Exceeds the ${LARGE_CALL_THRESHOLD_USD:,.0f} threshold — "
                "requires explicit approval before launching."
            )
        return "\n".join(lines)


def estimate_cost(
    config: EvalConfig,
    *,
    n_checkpoints: int,
    n_problems: int | None = None,
    pricing: ModelPricing | None = None,
    avg_prompt_tokens: int = 113,
    avg_completion_tokens: int | None = None,
    benchmark: str = "math500",
) -> CostEstimate:
    """Project the cost of a sweep before running it.

    Defaults are **measured**, not assumed: 713 completion and 113 prompt tokens, from
    1,600 samples of Qwen3-8B on the MATH-500 subset (measured on this backbone). The earlier
    default assumed every completion ran to the token cap, which over-projected the W3
    probe by more than 2× ($96.50 against a measured $44.43).

    Defaults are per-benchmark because the spread is large — 713 tokens on MATH-500
    against 1,247 on the hard band and 2,776 on AIME — and a single global figure made
    the $300 approval gate under-report by nearly 2x on the hard band.

    Pass `avg_completion_tokens=config.max_tokens` to recover the pessimistic upper bound.
    """
    pricing = pricing or TINKER_PRICING[config.model]
    n_problems = n_problems or config.n_problems
    if avg_completion_tokens is None:
        avg_completion_tokens = MEAN_COMPLETION_TOKENS.get(
            benchmark, DEFAULT_COMPLETION_TOKENS
        )

    total_samples = n_problems * config.samples_per_problem * n_checkpoints
    prompt_tokens = total_samples * avg_prompt_tokens
    completion_tokens = total_samples * avg_completion_tokens

    return CostEstimate(
        model=config.model,
        n_problems=n_problems,
        n_checkpoints=n_checkpoints,
        samples_per_problem=config.samples_per_problem,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        usd=pricing.cost(prompt_tokens, completion_tokens),
        assumptions={
            "avg_prompt_tokens": avg_prompt_tokens,
            "avg_completion_tokens": avg_completion_tokens,
        },
    )


def completed_units(records_path: str | Path) -> set[tuple[int, str, str]]:
    """(checkpoint, problem, mode) triples already on disk, for resuming a sweep."""
    from .records import read_records

    path = Path(records_path)
    if not path.exists():
        return set()
    return {(r.checkpoint_t, r.problem_id, r.mode) for r in read_records(path)}


def evaluate_checkpoint(
    generator: Generator,
    problems: Sequence[Problem],
    *,
    run_id: str,
    method: str,
    checkpoint_t: int,
    config: EvalConfig,
    writer: RecordWriter,
    chunk_size: int = 8,
    done: set[tuple[int, str, str]] | None = None,
    progress: bool = True,
) -> int:
    """Sample, grade, and record one checkpoint. Returns the number of records written.

    Generation is chunked and records are flushed after every chunk. This matters more
    than it looks: a pass@128 sweep is the expensive thing in this project, and a single
    `generate` call spanning all 200 problems would mean a crash or a rate-limit at
    problem 190 discards everything already paid for. With chunking, an interrupted run
    resumes from `done` and only re-samples what is genuinely missing.
    """
    written = 0
    done = done if done is not None else set()

    passes: list[tuple[str, int, float]] = [(MODE_SAMPLED, config.k, config.temperature)]
    if config.include_greedy:
        passes.append((MODE_GREEDY, 1, 0.0))

    for mode, n, temperature in passes:
        pending = [p for p in problems if (checkpoint_t, p.problem_id, mode) not in done]
        if progress and len(pending) < len(problems):
            print(
                f"    [{mode}] resuming: {len(problems) - len(pending)} of "
                f"{len(problems)} problems already recorded"
            )

        for start in range(0, len(pending), chunk_size):
            chunk = pending[start : start + chunk_size]
            batches = generator.generate(
                [build_prompt(problem) for problem in chunk],
                n=n,
                temperature=temperature,
                max_tokens=config.max_tokens,
                top_p=config.top_p if temperature > 0 else 1.0,
            )

            records = []
            empty = sum(1 for b in batches if not b)
            if empty:
                # A prompt that failed every retry yields nothing. We write records only
                # for what came back; `completed_units` will schedule the gaps on the
                # next run. Reported rather than swallowed, because a checkpoint that is
                # quietly short of samples would skew its solve-rate estimates.
                print(
                    f"    [{mode}] WARNING: {empty}/{len(chunk)} prompts returned no "
                    f"samples (service errors); they will be retried on resume",
                    flush=True,
                )
            for problem, generations in zip(chunk, batches):
                for sample_idx, generation in enumerate(generations):
                    result = grade(generation.text, problem.answer)
                    records.append(
                        SampleRecord(
                            run_id=run_id,
                            method=method,
                            checkpoint_t=checkpoint_t,
                            problem_id=problem.problem_id,
                            sample_idx=sample_idx,
                            mode=mode,
                            correct=result.correct,
                            extracted_answer=result.extracted,
                            raw_output=generation.text,
                            prompt_tokens=generation.prompt_tokens,
                            completion_tokens=generation.completion_tokens,
                            cost_usd=generation.cost_usd,
                            backend=generator.name,
                            temperature=temperature,
                            truncated=generation.truncated,
                        )
                    )
            writer.write_many(records)
            written += len(records)

            if progress:
                seen = min(start + chunk_size, len(pending))
                print(
                    f"    [{mode}] {seen}/{len(pending)} problems, {written} records",
                    flush=True,
                )

    return written


def actual_cost(records_path: str | Path) -> dict[str, float]:
    """Reconcile what a run actually cost against what was projected."""
    from .records import read_records

    totals = {"usd": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "n_samples": 0}
    truncated = 0
    for record in read_records(records_path):
        totals["usd"] += record.cost_usd
        totals["prompt_tokens"] += record.prompt_tokens
        totals["completion_tokens"] += record.completion_tokens
        totals["n_samples"] += 1
        truncated += int(record.truncated)

    totals["truncation_rate"] = truncated / totals["n_samples"] if totals["n_samples"] else 0.0
    return totals
