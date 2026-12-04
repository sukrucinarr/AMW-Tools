# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Benchmark runners + per-suite dataset integration."""

from skillevo.evaluator.benchmark import BenchmarkResult, BenchmarkRunner
from skillevo.evaluator.reporter import Reporter

__all__ = [
    "BenchmarkResult",
    "BenchmarkRunner",
    "Reporter",
]


def __getattr__(name: str):
    # Lazy re-export of dataset runners: importing them eagerly would
    # require the `datasets` / `swebench` extras at package-import time.
    swebench_names = {
        "SWEBenchRunner",
        "SWEBenchTask",
        "load_swebench_dataset",
        "checkout_repo",
        "evaluate_patch_docker",
        "get_agent_patch",
    }
    mbpp_names = {
        "MBPPRunner",
        "MBPPTask",
        "load_mbpp_dataset",
        "evaluate_code",
    }
    if name in swebench_names:
        from skillevo.evaluator.datasets import swebench as _swe

        return getattr(_swe, name)
    if name in mbpp_names:
        from skillevo.evaluator.datasets import mbpp as _mbpp

        return getattr(_mbpp, name)
    raise AttributeError(name)
