# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Emit benchmark results as JSON / markdown."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from skillevo.evaluator.benchmark import BenchmarkResult


class Reporter:
    def json(self, result: BenchmarkResult, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            json.dump(asdict(result), f, indent=2, default=str)

    def markdown(self, result: BenchmarkResult) -> str:
        lines = [
            f"# Benchmark: {result.suite}",
            "",
            f"- total: {result.total}",
            f"- passed: {result.passed}",
            f"- pass@1: {result.pass_at_1:.3f}",
        ]
        if result.pass_pow_k is not None:
            lines.append(f"- pass^k: {result.pass_pow_k:.3f}")
        lines.append(f"- wall: {result.wall_time_s:.2f}s")
        return "\n".join(lines)
