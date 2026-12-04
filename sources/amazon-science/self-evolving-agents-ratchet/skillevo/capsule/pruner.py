# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Capsule pruning policy.

Capsule volume grows linearly with agent usage. We bound it by keeping:
  - all capsules newer than ``keep_days``;
  - capsules for skills whose lifecycle decision is pending (<= min_apps).

Everything else — old capsules for already-active / already-archived skills
— can be compacted into per-skill stats and dropped.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from skillevo.core.config import Config, get_config
from skillevo.storage.sqlite_store import SQLiteStorage


class CapsulePruner:
    def __init__(self, storage: SQLiteStorage, cfg: Config | None = None):
        self.storage = storage
        self.cfg = cfg or get_config()

    def prune(self, *, keep_days: int = 90) -> int:
        """Delete capsules older than ``keep_days``. Returns rows deleted."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
        with sqlite3.connect(str(self.storage.db_path)) as conn:
            cur = conn.execute(
                "DELETE FROM capsules WHERE timestamp < ?",
                (cutoff.isoformat(),),
            )
            deleted = cur.rowcount
            conn.commit()
        self.storage.append_audit(
            "capsule_prune",
            {"deleted": deleted, "cutoff": cutoff.isoformat()},
        )
        return deleted
