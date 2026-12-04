# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Write-path for capsules.

All runs (success, failure, skip, validation-fail) must be written here so
the aggregator and curator see a representative sample. Silently dropping
failures is the fastest way to erode scoring accuracy.
"""

from __future__ import annotations

from typing import Any

from skillevo.core.types import Capsule, ExecutionResult, Outcome
from skillevo.storage.sqlite_store import SQLiteStorage


class CapsuleStore:
    def __init__(
        self,
        storage: SQLiteStorage,
        *,
        default_metadata: dict | None = None,
    ):
        self.storage = storage
        self.default_metadata = dict(default_metadata or {})

    def record(
        self,
        *,
        skill_id: str,
        skill_version: str,
        task_id: str | None,
        context: dict,
        inputs: dict,
        result: ExecutionResult,
        metadata: dict | None = None,
    ) -> Capsule:
        merged = {**self.default_metadata, **(metadata or {})}
        cap = Capsule(
            skill_id=skill_id,
            skill_version=skill_version,
            task_id=task_id,
            context=context,
            inputs=inputs,
            outcome=result.outcome,
            output=_sanitise(result.output),
            error=result.error,
            validation_passed=result.validation_passed,
            execution_time_ms=result.execution_time_ms,
            metadata=merged,
        )
        self.storage.save_capsule(cap)
        return cap

    def record_skip(
        self,
        *,
        skill_id: str,
        skill_version: str,
        task_id: str | None,
        context: dict,
        reason: str,
        inputs: dict | None = None,
        metadata: dict | None = None,
    ) -> Capsule:
        merged = {**self.default_metadata, **(metadata or {})}
        cap = Capsule(
            skill_id=skill_id,
            skill_version=skill_version,
            task_id=task_id,
            context=context,
            inputs=inputs or {},
            outcome=Outcome.SKIPPED,
            error=reason,
            metadata=merged,
        )
        self.storage.save_capsule(cap)
        return cap


def _sanitise(value: Any) -> Any:
    """Ensure the value round-trips through JSON for storage."""
    try:
        import json

        json.dumps(value)
        return value
    except TypeError:
        return repr(value)
