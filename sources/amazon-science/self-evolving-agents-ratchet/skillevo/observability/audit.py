# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Convenience helpers over the audit_log table."""

from __future__ import annotations

from skillevo.storage.sqlite_store import SQLiteStorage


class AuditTrail:
    def __init__(self, storage: SQLiteStorage):
        self.storage = storage

    def record(self, event: str, **payload) -> None:
        self.storage.append_audit(event, payload)

    def recent(self, limit: int = 50) -> list[dict]:
        return self.storage.recent_audit(limit)
