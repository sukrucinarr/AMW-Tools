# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Dataset-specific loaders and evaluators.

Each module here handles one benchmark end-to-end: loading the spec,
picking a subset, preparing the working environment, and evaluating the
agent's output against the benchmark's ground-truth protocol.

The top-level ``evaluator.benchmark.BenchmarkRunner`` stays dataset-agnostic
and only sees ``AgentEngine.run(task_dict) → TaskResult``.
"""

from skillevo.evaluator.datasets.mbpp import (
    MBPPRunner,
    MBPPTask,
    evaluate_code,
    load_mbpp_dataset,
)
from skillevo.evaluator.datasets.mbpp import select_tasks as select_mbpp_tasks
from skillevo.evaluator.datasets.swebench import (
    SWEBenchRunner,
    SWEBenchTask,
    checkout_repo,
    evaluate_patch_docker,
    get_agent_patch,
    load_swebench_dataset,
)
from skillevo.evaluator.datasets.swebench import select_tasks as select_swebench_tasks

# Note: two ``select_tasks`` implementations exist (one per benchmark); do
# not re-export either at package level to avoid a naming conflict. Import
# directly from the submodule you want.

__all__ = [
    "MBPPRunner",
    "MBPPTask",
    "SWEBenchRunner",
    "SWEBenchTask",
    "checkout_repo",
    "evaluate_code",
    "evaluate_patch_docker",
    "get_agent_patch",
    "load_mbpp_dataset",
    "load_swebench_dataset",
    "select_mbpp_tasks",
    "select_swebench_tasks",
]
