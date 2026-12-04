# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""On-disk cache for solver LLM responses.

The eval pass runs the solver against a fixed held-out split every
round. Without a cache that's ~10× the same Bedrock calls over a
10-round run. This module memoises those responses so round 1+
reuses round 0's answers.

Design notes:
  * Cache key hashes model id, prompt text, and task inputs — prompts
    edit often, and a cache that silently served stale-prompt
    responses after an edit would be a correctness bug.
  * One JSON file per entry under ``<scope_root>/solver_cache/<dataset>/``
    so a single task can be inspected, diff'd, or deleted without a
    load-whole-DB detour. Slower than SQLite at 10k+ entries but we
    rarely have that many baseline tasks in practice.
  * Read-through on the eval pass only. The training pass
    deliberately bypasses the cache so synthesis keeps seeing fresh
    solver variance — preserves natural variance the curator uses to
    distinguish genuinely hard tasks from occasionally-tricky ones.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from skillevo.core.types import ExecutionResult, Outcome


@dataclass
class CacheEntry:
    task_id: str
    dataset_key: str
    model_id: str
    prompt_hash: str  # hash of system+user prompts actually sent
    input_hash: str   # hash of (prompt, example_assert, problem_statement, ...)
    outcome: str      # Outcome value as str
    output: Any       # {"code": ...} or {"patch": ...}
    error: str | None
    stored_at: float  # unix timestamp

    def to_execution_result(self) -> ExecutionResult:
        return ExecutionResult(
            outcome=Outcome(self.outcome),
            output=self.output,
            error=self.error,
            execution_time_ms=0.0,
            validation_passed=None,
        )


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _key_hash(model_id: str, prompt_hash: str, input_hash: str) -> str:
    joined = f"{model_id}|{prompt_hash}|{input_hash}"
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


class SolverCache:
    """Read-through cache of solver ExecutionResults.

    Disabled by default; the loop opts in via --solver-cache (or
    SKILLEVO_SOLVER_CACHE=1 from the CLI path).
    """

    def __init__(self, root: Path, *, enabled: bool = True):
        self.root = Path(root)
        self.enabled = enabled
        self._hits = 0
        self._misses = 0
        self._writes = 0
        if self.enabled:
            self.root.mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------- queries

    def get(
        self,
        *,
        task_id: str,
        dataset_key: str,
        model_id: str,
        prompt_text: str,
        input_text: str,
    ) -> ExecutionResult | None:
        if not self.enabled:
            return None
        path = self._path(task_id, dataset_key, model_id, prompt_text, input_text)
        if not path.exists():
            self._misses += 1
            return None
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            self._misses += 1
            return None
        entry = CacheEntry(**data)
        self._hits += 1
        return entry.to_execution_result()

    def put(
        self,
        *,
        task_id: str,
        dataset_key: str,
        model_id: str,
        prompt_text: str,
        input_text: str,
        result: ExecutionResult,
    ) -> None:
        if not self.enabled:
            return
        prompt_hash = _sha(prompt_text)
        input_hash = _sha(input_text)
        path = self._path_for_hashes(
            task_id, dataset_key, model_id, prompt_hash, input_hash
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = CacheEntry(
            task_id=task_id,
            dataset_key=dataset_key,
            model_id=model_id,
            prompt_hash=prompt_hash,
            input_hash=input_hash,
            outcome=result.outcome.value,
            output=result.output,
            error=result.error,
            stored_at=time.time(),
        )
        path.write_text(json.dumps(entry.__dict__, default=str, indent=2))
        self._writes += 1

    # ---------------------------------------------------------- ops / admin

    def stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "enabled": self.enabled,
            "root": str(self.root),
            "hits": self._hits,
            "misses": self._misses,
            "writes": self._writes,
            "hit_rate": self._hits / total if total else 0.0,
            "entries_on_disk": sum(1 for _ in self.root.rglob("*.json"))
            if self.enabled and self.root.exists()
            else 0,
        }

    def clear(self, *, dataset_key: str | None = None) -> int:
        """Delete cache entries. If ``dataset_key`` is None, wipe all.

        Returns the count of deleted files.
        """
        if not self.root.exists():
            return 0
        target = (
            self.root / _safe_name(dataset_key)
            if dataset_key is not None
            else self.root
        )
        if not target.exists():
            return 0
        n = 0
        for p in target.rglob("*.json"):
            try:
                p.unlink()
                n += 1
            except OSError:
                pass
        return n

    def prune_older_than(self, *, seconds: float) -> int:
        """Delete entries whose stored_at is older than ``now - seconds``.

        Returns the count deleted. Useful for invalidating a week of
        baseline responses after a prompt edit.
        """
        if not self.root.exists():
            return 0
        cutoff = time.time() - seconds
        n = 0
        for p in self.root.rglob("*.json"):
            try:
                data = json.loads(p.read_text())
                if float(data.get("stored_at", 0)) < cutoff:
                    p.unlink()
                    n += 1
            except (OSError, json.JSONDecodeError):
                pass
        return n

    # ----------------------------------------------------------- helpers

    def _path(
        self,
        task_id: str,
        dataset_key: str,
        model_id: str,
        prompt_text: str,
        input_text: str,
    ) -> Path:
        return self._path_for_hashes(
            task_id, dataset_key, model_id, _sha(prompt_text), _sha(input_text)
        )

    def _path_for_hashes(
        self,
        task_id: str,
        dataset_key: str,
        model_id: str,
        prompt_hash: str,
        input_hash: str,
    ) -> Path:
        key = _key_hash(model_id, prompt_hash, input_hash)
        return (
            self.root
            / _safe_name(dataset_key)
            / f"{_safe_name(task_id)}_{key}.json"
        )


def _safe_name(s: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in (s or ""))
