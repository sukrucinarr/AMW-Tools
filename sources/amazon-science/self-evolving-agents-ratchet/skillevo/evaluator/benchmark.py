# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Generic benchmark runner.

A benchmark is a JSONL file where each line is a task dict that will be
passed to ``AgentEngine.run``. The runner collects pass@1 and pass^k
(consistency across k runs — ``pass^k = (pass@1)^k`` under i.i.d. assumption;
we estimate it empirically by running each task k times).

The harness does NOT ship with dataset loaders for MBPP+/SWE-Bench/GAIA —
those should be dropped under ``evals/`` and referenced by path. This keeps
the core package small and free of dataset-specific dependencies.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from skillevo.engine.engine import Engine, TaskResult
from skillevo.observability.logger import get_logger

logger = get_logger("evaluator")


@dataclass
class BenchmarkResult:
    suite: str
    total: int
    passed: int
    pass_at_1: float
    pass_pow_k: float | None
    wall_time_s: float
    per_task: list[dict] = field(default_factory=list)


class BenchmarkRunner:
    def __init__(self, engine: Engine):
        self.engine = engine

    def run(
        self,
        suite_name: str,
        tasks_path: Path,
        *,
        k: int = 1,
        limit: int | None = None,
    ) -> BenchmarkResult:
        tasks = list(_read_jsonl(tasks_path))
        if limit is not None:
            tasks = tasks[:limit]
        start = time.perf_counter()
        per_task: list[dict] = []
        passed_any = 0
        passed_all = 0
        for task in tasks:
            runs: list[TaskResult] = [self.engine.run(task) for _ in range(k)]
            any_ok = any(r.success for r in runs)
            all_ok = all(r.success for r in runs) if k > 1 else any_ok
            if any_ok:
                passed_any += 1
            if all_ok:
                passed_all += 1
            per_task.append(
                {
                    "id": task.get("id"),
                    "runs": k,
                    "any_pass": any_ok,
                    "all_pass": all_ok,
                    "final_error": runs[-1].final.error if runs[-1].final else None,
                }
            )
        wall = time.perf_counter() - start
        total = len(tasks)
        return BenchmarkResult(
            suite=suite_name,
            total=total,
            passed=passed_any,
            pass_at_1=passed_any / total if total else 0.0,
            pass_pow_k=(passed_all / total) if (k > 1 and total) else None,
            wall_time_s=wall,
            per_task=per_task,
        )


def _read_jsonl(path: Path):
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            yield json.loads(line)
