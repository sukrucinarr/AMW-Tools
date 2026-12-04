# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Snapshot + restore for the skill bank (skill bank = YAML skills + DB).

A snapshot parks three artifacts into ``<scope_root>/checkpoints/<name>/``
(``<scope_root>`` is ``results/<suite>/`` in per-dataset mode, the run
dir in per-run mode):
  * the live SQLite DB copy,
  * the ``skills/`` dir of YAML files,
  * the ``meta_skills/`` dir of Markdown files.

Named dirs:
  * ``<ts>_<run_id>_init``                  — pre-round-0 baseline.
  * ``<ts>_<run_id>_round_<NN>``            — end-of-round successful state.
  * ``<ts>_<run_id>_round_<NN>_rolled_back``— bad state captured BEFORE
    rollback reverts it. GC-exempt: stays for the life of the run dir
    so you can audit what the bad round tried to change.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from skillevo.core.config import Config


class CheckpointManager:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.root = cfg.results_dir / "checkpoints"
        self.root.mkdir(parents=True, exist_ok=True)

    def snapshot(self, label: str = "") -> Path:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        name = f"{ts}_{label}" if label else ts
        dest = self.root / name
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.cfg.db_path, dest / self.cfg.db_path.name)
        if self.cfg.skills_dir.exists():
            shutil.copytree(self.cfg.skills_dir, dest / "skills", dirs_exist_ok=True)
        if self.cfg.meta_skills_dir.exists():
            shutil.copytree(
                self.cfg.meta_skills_dir, dest / "meta_skills", dirs_exist_ok=True
            )
        return dest

    def list_snapshots(self) -> list[Path]:
        return sorted([p for p in self.root.iterdir() if p.is_dir()])

    def restore(self, snapshot: Path) -> None:
        if not snapshot.exists():
            raise FileNotFoundError(snapshot)
        shutil.copy2(snapshot / self.cfg.db_path.name, self.cfg.db_path)
        if (snapshot / "skills").exists():
            shutil.rmtree(self.cfg.skills_dir, ignore_errors=True)
            shutil.copytree(snapshot / "skills", self.cfg.skills_dir)
        if (snapshot / "meta_skills").exists():
            shutil.rmtree(self.cfg.meta_skills_dir, ignore_errors=True)
            shutil.copytree(snapshot / "meta_skills", self.cfg.meta_skills_dir)
