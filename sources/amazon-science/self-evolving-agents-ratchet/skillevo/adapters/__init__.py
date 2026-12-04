# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Suite adapter registry — public plug-in surface for custom tasks.

The two built-in suites (MBPP+ and SWE-bench Verified) live inside the
training-loop driver at ``scripts/run_skill_loop.py`` for historical
reasons. This module exposes the same registration mechanism as a
public API so customers can plug in their own task type without
forking the driver.

A custom adapter is a subclass of ``SuiteAdapter`` that implements two
methods — ``load`` (dataset → train + eval task lists) and ``run``
(execute one pass over a task list, return a ``BenchResult``). Once
registered via ``register("my_suite", MyAdapter)``, the adapter is
available to ``run_skill_loop.py --suite my_suite``.

External adapters are loaded by setting the environment variable
``SKILLEVO_ADAPTERS`` to a comma-separated list of module names or
file paths. Each module must call ``register(...)`` at import time.

    export SKILLEVO_ADAPTERS=examples.custom_task.adapter
    python scripts/run_skill_loop.py csv_extract --rounds 5

See ``examples/custom_task/`` for a worked end-to-end example.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol


@dataclass
class BenchResult:
    """What ``SuiteAdapter.run()`` must return."""

    total: int
    resolved: int
    pass_at_1: float


class SuiteAdapter(Protocol):
    """Thin interface so the loop body doesn't know MBPP from SWE-Bench
    from a customer's CSV-extraction task.

    Subclasses set ``self.name`` (matches the ``--suite`` arg) and
    implement ``load`` + ``run``. See ``examples/custom_task/adapter.py``
    for a worked example.
    """

    name: str

    def load(
        self,
        n_train: int,
        n_eval: int,
        seed: int,
        **suite_kwargs: Any,
    ) -> tuple[list, list]:
        """Return ``(train_tasks, eval_tasks)``. Each task is whatever
        opaque object your ``run`` method consumes — typically a dict
        with ``id``, ``description``, ``tags``, ``triggers``, ``inputs``.

        Honor ``train_ids`` / ``eval_ids`` keyword args when present
        (these come from a checked-in subset JSON) and use them
        verbatim, ignoring n_train/n_eval/seed in that case.
        """
        ...

    def run(
        self,
        engine,
        capsules,
        tasks: list,
        **suite_kwargs: Any,
    ) -> BenchResult:
        """Execute one pass over ``tasks`` using ``engine`` (the Router
        + Solver), persist ``Capsule`` rows via ``capsules``, and
        return a ``BenchResult`` summarising pass@1 over the pass."""
        ...

    def pack_cli_kwargs(self, args: Any) -> dict[str, Any]:
        """Translate parsed CLI args into the ``suite_kwargs`` dict
        that ``load`` and ``run`` will receive. Default returns empty;
        override to forward your suite's flags.
        """
        return {}


# ---------------------------------------------------------------- registry
#
# Stored as factories (zero-arg callables that return an adapter
# instance) so registration is cheap and the adapter only constructs
# when actually used.

ADAPTERS: dict[str, Callable[[], SuiteAdapter]] = {}


def register(name: str, factory: Callable[[], SuiteAdapter]) -> None:
    """Register a suite adapter factory under ``name``.

    Idempotent on identical (name, factory) pairs; raises on
    conflicting registration so two plug-ins can't silently clobber
    each other.
    """
    existing = ADAPTERS.get(name)
    if existing is not None and existing is not factory:
        raise ValueError(
            f"adapter {name!r} is already registered to {existing!r}; "
            f"cannot replace with {factory!r}"
        )
    ADAPTERS[name] = factory


def get(name: str) -> SuiteAdapter:
    """Construct and return the adapter named ``name``."""
    if name not in ADAPTERS:
        raise KeyError(
            f"unknown suite {name!r}; registered: {sorted(ADAPTERS)}. "
            f"Set SKILLEVO_ADAPTERS to load external adapters."
        )
    return ADAPTERS[name]()


def names() -> list[str]:
    """Sorted list of registered suite names — what argparse should
    show as the ``--suite`` choices."""
    return sorted(ADAPTERS)


# ---------------------------------------------------------------- discovery


def load_external_adapters(spec: str | None = None) -> list[str]:
    """Load adapters declared in ``SKILLEVO_ADAPTERS``.

    Each entry is either a Python module name (importable from
    ``sys.path``) or a path to a ``.py`` file. The module is imported,
    which is expected to call ``register(...)`` at module level.

    Returns the list of entries that loaded successfully (any
    ImportError or registration failure is re-raised so customers see
    why their plug-in didn't take effect).
    """
    spec = spec if spec is not None else os.environ.get("SKILLEVO_ADAPTERS", "")
    if not spec.strip():
        return []
    loaded: list[str] = []
    for raw in spec.split(","):
        entry = raw.strip()
        if not entry:
            continue
        if entry.endswith(".py") or "/" in entry:
            path = Path(entry).expanduser().resolve()
            if not path.exists():
                raise FileNotFoundError(f"SKILLEVO_ADAPTERS path not found: {path}")
            mod_name = f"_skillevo_adapter_{path.stem}"
            spec_obj = importlib.util.spec_from_file_location(mod_name, path)
            if spec_obj is None or spec_obj.loader is None:
                raise ImportError(f"could not build module spec for {path}")
            module = importlib.util.module_from_spec(spec_obj)
            sys.modules[mod_name] = module
            spec_obj.loader.exec_module(module)
        else:
            importlib.import_module(entry)
        loaded.append(entry)
    return loaded
