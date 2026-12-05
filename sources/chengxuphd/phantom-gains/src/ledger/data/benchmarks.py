"""Benchmark and evolution-stream selection, shared by every audited method.

Two axes, deliberately separate:

**Which problems we score** (`load_benchmark`) — MATH-500 for comparability with
TTRL-Guard and R-Zero, AIME for uncontaminated expansion measurement. They are
complementary: MATH-500 holds the corruptible problems (149), AIME the expandable ones
(24 at k=128).

**Which problems the method learns from** (`load_evolution_stream`) — normally the MATH
training split, verified disjoint from whatever we score. The exception is `self`, where
a method trains on the evaluation problems *unlabelled*. That is not a shortcut; it is
what TTRL actually does as a test-time method, and for the hard-problem arm it is the
only way to put the majority vote into the unreliable regime the hypothesis is about.

Any run using `self` must say so in the paper: its "learned" transitions include
self-training on the scored problems, so it is not protocol-matched to a disjoint-stream
run and the two are not directly comparable.
"""

from __future__ import annotations

from dataclasses import dataclass

from .aime import load_aime
from .math500 import Problem, load_subset
from .math_train import load_stream

BENCHMARKS = ("math500", "aime", "hardband", "hardband-l")
STREAMS = ("math-train", "math-train-hard", "self")


@dataclass(frozen=True, slots=True)
class BenchmarkSpec:
    """Everything a run needs to know about what it evaluates and what it learns from."""

    benchmark: str
    stream: str
    eval_problems: list[Problem]
    stream_problems: list[Problem]
    stream_is_eval: bool

    @property
    def description(self) -> str:
        source = "the evaluation set, unlabelled" if self.stream_is_eval else self.stream
        return (
            f"eval={self.benchmark} ({len(self.eval_problems)} problems), "
            f"stream={source} ({len(self.stream_problems)} problems)"
        )


def load_benchmark(name: str, n: int | None = None) -> list[Problem]:
    if name == "math500":
        return load_subset(n=n)
    if name == "hardband":
        from .hardband import load_subset as load_hardband

        return load_hardband(n=n)
    if name == "hardband-l":
        from .hardband import LARGE_SUBSET, load_subset as load_hardband

        return load_hardband(path=LARGE_SUBSET, n=n)
    if name == "aime":
        problems, _ = load_aime()
        if n is not None and n < len(problems):
            stride = len(problems) / n
            return [problems[int(i * stride)] for i in range(n)]
        return problems
    raise ValueError(f"unknown benchmark {name!r}; expected one of {BENCHMARKS}")


def load_evolution_stream(
    stream: str, eval_problems: list[Problem], n: int, benchmark: str = "math500"
) -> tuple[list[Problem], bool]:
    """Return (stream problems, whether the stream *is* the evaluation set)."""
    if stream == "self":
        # Cycle the evaluation problems to fill the requested budget. Faithful TTRL:
        # no labels are used, only the model's own majority vote.
        if not eval_problems:
            raise ValueError("cannot use stream='self' with an empty evaluation set")
        repeated = [eval_problems[i % len(eval_problems)] for i in range(n)]
        return repeated, True
    # The hard band is selected out of the MATH training pool, so its problems appear
    # there by construction. They must be filtered from the stream (they are), but their
    # presence is not evidence of a leaked split.
    carved_from_pool = benchmark.startswith("hardband")
    if stream == "math-train":
        problems, _ = load_stream(n=n, exclude=eval_problems, expect_overlap=carved_from_pool)
        return problems, False
    if stream == "math-train-hard":
        problems, _ = load_stream(
            n=n, exclude=eval_problems, min_level=5, expect_overlap=carved_from_pool
        )
        return problems, False
    raise ValueError(f"unknown stream {stream!r}; expected one of {STREAMS}")


def resolve(
    benchmark: str = "math500",
    stream: str = "math-train",
    *,
    n_eval: int | None = None,
    n_stream: int = 768,
) -> BenchmarkSpec:
    eval_problems = load_benchmark(benchmark, n=n_eval)
    stream_problems, is_self = load_evolution_stream(
        stream, eval_problems, n_stream, benchmark=benchmark
    )
    return BenchmarkSpec(
        benchmark=benchmark,
        stream=stream,
        eval_problems=eval_problems,
        stream_problems=stream_problems,
        stream_is_eval=is_self,
    )
