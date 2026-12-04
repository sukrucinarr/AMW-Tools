# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SQLite-backed storage for skills, meta-skills, capsules, stats, audit."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from skillevo.core.types import (
    Attribution,
    Capsule,
    Confidence,
    Guidance,
    MetaSkill,
    Outcome,
    Skill,
    SkillStats,
    SkillStatus,
    Verdict,
)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (SkillStatus, Outcome)):
        return obj.value
    raise TypeError(f"Not JSON-serialisable: {type(obj)}")


def _dumps(data: Any) -> str:
    return json.dumps(data, default=_json_default, sort_keys=True)


def _parse_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class SQLiteStorage:
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS skills (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        version TEXT NOT NULL,
        status TEXT NOT NULL,
        data TEXT NOT NULL,
        created_at TEXT,
        updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS meta_skills (
        id TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        status TEXT NOT NULL,
        data TEXT NOT NULL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS capsules (
        id TEXT PRIMARY KEY,
        skill_id TEXT NOT NULL,
        skill_version TEXT NOT NULL,
        task_id TEXT,
        outcome TEXT NOT NULL,
        round_idx INTEGER NOT NULL DEFAULT -1,
        data TEXT NOT NULL,
        timestamp TEXT
    );

    CREATE INDEX IF NOT EXISTS idx_capsules_skill ON capsules(skill_id, timestamp);
    CREATE INDEX IF NOT EXISTS idx_capsules_outcome ON capsules(outcome, timestamp);
    CREATE INDEX IF NOT EXISTS idx_capsules_round ON capsules(round_idx, timestamp);

    CREATE TABLE IF NOT EXISTS skill_stats (
        skill_id TEXT PRIMARY KEY,
        data TEXT NOT NULL,
        updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event TEXT NOT NULL,
        data TEXT NOT NULL,
        timestamp TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS verdicts (
        id TEXT PRIMARY KEY,
        task_id TEXT,
        skill_id TEXT NOT NULL,
        round_idx INTEGER NOT NULL,
        outcome TEXT NOT NULL,
        data TEXT NOT NULL,
        timestamp TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS idx_verdicts_skill ON verdicts(skill_id, timestamp);
    CREATE INDEX IF NOT EXISTS idx_verdicts_round ON verdicts(round_idx, timestamp);
    """

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    # ------------------------------------------------------------------ infra

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(self.SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------------------------------------------------------------- skills

    def save_skill(self, skill: Skill) -> None:
        data = _dumps(asdict(skill))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO skills (id, name, version, status, data, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    version=excluded.version,
                    status=excluded.status,
                    data=excluded.data,
                    updated_at=excluded.updated_at
                """,
                (
                    skill.id,
                    skill.name,
                    skill.version,
                    skill.status.value,
                    data,
                    skill.created_at.isoformat(),
                    skill.updated_at.isoformat(),
                ),
            )

    def get_skill(self, skill_id: str) -> Optional[Skill]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM skills WHERE id = ?", (skill_id,)
            ).fetchone()
        if row is None:
            return None
        return _skill_from_dict(json.loads(row["data"]))

    def list_skills(self, status: Optional[str] = None) -> list[Skill]:
        with self._connect() as conn:
            if status is None:
                rows = conn.execute("SELECT data FROM skills").fetchall()
            else:
                rows = conn.execute(
                    "SELECT data FROM skills WHERE status = ?", (status,)
                ).fetchall()
        return [_skill_from_dict(json.loads(r["data"])) for r in rows]

    def delete_skill(self, skill_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM skills WHERE id = ?", (skill_id,))

    # ---------------------------------------------------------- meta-skills

    def save_metaskill(self, ms: MetaSkill) -> None:
        data = _dumps(asdict(ms))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO meta_skills (id, description, status, data, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    description=excluded.description,
                    status=excluded.status,
                    data=excluded.data
                """,
                (
                    ms.id,
                    ms.description,
                    ms.status.value,
                    data,
                    ms.created_at.isoformat(),
                ),
            )

    def get_metaskill(self, ms_id: str) -> Optional[MetaSkill]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM meta_skills WHERE id = ?", (ms_id,)
            ).fetchone()
        if row is None:
            return None
        return _metaskill_from_dict(json.loads(row["data"]))

    def list_metaskills(self, status: Optional[str] = None) -> list[MetaSkill]:
        with self._connect() as conn:
            if status is None:
                rows = conn.execute("SELECT data FROM meta_skills").fetchall()
            else:
                rows = conn.execute(
                    "SELECT data FROM meta_skills WHERE status = ?", (status,)
                ).fetchall()
        return [_metaskill_from_dict(json.loads(r["data"])) for r in rows]

    # ------------------------------------------------------------- capsules

    def save_capsule(self, capsule: Capsule) -> None:
        data = _dumps(asdict(capsule))
        # round_idx lives on metadata as a dict key; promote it to its
        # own column so queries can filter by round without parsing
        # the JSON blob.
        md = capsule.metadata or {}
        try:
            round_idx = int(md.get("round_idx", -1))
        except (TypeError, ValueError):
            round_idx = -1
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO capsules
                    (id, skill_id, skill_version, task_id, outcome,
                     round_idx, data, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    capsule.id,
                    capsule.skill_id,
                    capsule.skill_version,
                    capsule.task_id,
                    capsule.outcome.value,
                    round_idx,
                    data,
                    capsule.timestamp.isoformat(),
                ),
            )

    def get_capsules_for_skill(
        self, skill_id: str, limit: int = 100
    ) -> list[Capsule]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT data FROM capsules WHERE skill_id = ? "
                "ORDER BY timestamp DESC LIMIT ?",
                (skill_id, limit),
            ).fetchall()
        return [_capsule_from_dict(json.loads(r["data"])) for r in rows]

    def query_capsules(
        self,
        skill_id: Optional[str] = None,
        outcome: Optional[str] = None,
        since: Optional[datetime] = None,
        round_idx: Optional[int] = None,
        min_round_idx: Optional[int] = None,
        limit: int = 100,
    ) -> list[Capsule]:
        clauses = []
        params: list[Any] = []
        if skill_id is not None:
            clauses.append("skill_id = ?")
            params.append(skill_id)
        if outcome is not None:
            clauses.append("outcome = ?")
            params.append(outcome)
        if since is not None:
            clauses.append("timestamp >= ?")
            params.append(since.isoformat())
        if round_idx is not None:
            clauses.append("round_idx = ?")
            params.append(int(round_idx))
        if min_round_idx is not None:
            clauses.append("round_idx >= ?")
            params.append(int(min_round_idx))
        sql = "SELECT data FROM capsules"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_capsule_from_dict(json.loads(r["data"])) for r in rows]

    # ---------------------------------------------------------------- stats

    def save_stats(self, stats: SkillStats) -> None:
        data = _dumps(asdict(stats))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO skill_stats (skill_id, data, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(skill_id) DO UPDATE SET
                    data=excluded.data,
                    updated_at=excluded.updated_at
                """,
                (stats.skill_id, data, datetime.now(timezone.utc).isoformat()),
            )

    def get_stats(self, skill_id: str) -> Optional[SkillStats]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data FROM skill_stats WHERE skill_id = ?", (skill_id,)
            ).fetchone()
        if row is None:
            return None
        return _stats_from_dict(json.loads(row["data"]))

    # ------------------------------------------------------------- verdicts

    def save_verdict(self, v: Verdict) -> None:
        data = _dumps(asdict(v))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO verdicts
                    (id, task_id, skill_id, round_idx, outcome, data, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    v.id,
                    v.task_id,
                    v.skill_id,
                    v.round_idx,
                    v.outcome.value,
                    data,
                    v.timestamp.isoformat(),
                ),
            )

    def query_verdicts(
        self,
        skill_id: Optional[str] = None,
        round_idx: Optional[int] = None,
        min_round_idx: Optional[int] = None,
        since: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[Verdict]:
        clauses: list[str] = []
        params: list[Any] = []
        if skill_id is not None:
            clauses.append("skill_id = ?")
            params.append(skill_id)
        if round_idx is not None:
            clauses.append("round_idx = ?")
            params.append(round_idx)
        if min_round_idx is not None:
            clauses.append("round_idx >= ?")
            params.append(int(min_round_idx))
        if since is not None:
            clauses.append("timestamp >= ?")
            params.append(since.isoformat())
        sql = "SELECT data FROM verdicts"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_verdict_from_dict(json.loads(r["data"])) for r in rows]

    # -------------------------------------------------------------- audit

    def append_audit(self, event: str, payload: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (event, data, timestamp) VALUES (?, ?, ?)",
                (event, _dumps(payload), datetime.now(timezone.utc).isoformat()),
            )

    def recent_audit(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT event, data, timestamp FROM audit_log "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"event": r["event"], "data": json.loads(r["data"]), "timestamp": r["timestamp"]}
            for r in rows
        ]


# ---------------------------------------------------------------- helpers


def _skill_from_dict(d: dict) -> Skill:
    g = d.get("guidance") or {}
    return Skill(
        id=d["id"],
        name=d["name"],
        version=d["version"],
        description=d.get("description", ""),
        signals_match=d.get("signals_match", []),
        preconditions=d.get("preconditions", []),
        tags=d.get("tags", []),
        status=SkillStatus(d.get("status", "candidate")),
        author=d.get("author", "auto"),
        intent=d.get("intent", ""),
        io_schema=d.get("io_schema", {}),
        guidance=Guidance(
            applies_when=g.get("applies_when", ""),
            key_insight=g.get("key_insight", ""),
            common_pitfalls=list(g.get("common_pitfalls", [])),
            verify_before_returning=g.get("verify_before_returning", ""),
        ),
        embedding=[float(x) for x in d.get("embedding", [])],
        do_not_retire=bool(d.get("do_not_retire", False)),
        created_at=_parse_datetime(d.get("created_at")) or datetime.now(timezone.utc),
        updated_at=_parse_datetime(d.get("updated_at")) or datetime.now(timezone.utc),
    )


def _metaskill_from_dict(d: dict) -> MetaSkill:
    return MetaSkill(
        id=d["id"],
        description=d.get("description", ""),
        suite=d.get("suite", "") or "",
        body=d.get("body", ""),
        status=SkillStatus(d.get("status", "active")),
        created_at=_parse_datetime(d.get("created_at")) or datetime.now(timezone.utc),
    )


def _verdict_from_dict(d: dict) -> Verdict:
    # Prefer the new 4-way attribution; fall back to the legacy bool
    # `helped` for rows written before the schema change.
    raw_attr = d.get("attribution")
    if isinstance(raw_attr, str):
        try:
            attribution = Attribution(raw_attr)
        except ValueError:
            attribution = Attribution.UNKNOWN
    else:
        helped = d.get("helped")
        if helped is True:
            attribution = Attribution.HELPED
        elif helped is False:
            attribution = Attribution.HURT
        else:
            attribution = Attribution.UNKNOWN
    raw_conf = d.get("confidence")
    if isinstance(raw_conf, str):
        try:
            confidence = Confidence(raw_conf)
        except ValueError:
            confidence = Confidence.LOW
    else:
        confidence = Confidence.LOW
    return Verdict(
        id=d.get("id", ""),
        task_id=d.get("task_id"),
        skill_id=d.get("skill_id", ""),
        round_idx=int(d.get("round_idx", -1)),
        outcome=Outcome(d.get("outcome", "skipped")),
        verdict_text=d.get("verdict_text", ""),
        attribution=attribution,
        confidence=confidence,
        pattern=d.get("pattern", ""),
        timestamp=_parse_datetime(d.get("timestamp")) or datetime.now(timezone.utc),
    )


def _capsule_from_dict(d: dict) -> Capsule:
    return Capsule(
        id=d["id"],
        skill_id=d.get("skill_id", ""),
        skill_version=d.get("skill_version", ""),
        task_id=d.get("task_id"),
        context=d.get("context", {}),
        inputs=d.get("inputs", {}),
        outcome=Outcome(d.get("outcome", "skipped")),
        output=d.get("output"),
        error=d.get("error"),
        validation_passed=d.get("validation_passed"),
        execution_time_ms=float(d.get("execution_time_ms", 0.0)),
        timestamp=_parse_datetime(d.get("timestamp")) or datetime.now(timezone.utc),
        metadata=d.get("metadata", {}),
    )


def _stats_from_dict(d: dict) -> SkillStats:
    return SkillStats(
        skill_id=d["skill_id"],
        total_applications=int(d.get("total_applications", 0)),
        success_count=int(d.get("success_count", 0)),
        fail_count=int(d.get("fail_count", 0)),
        skip_count=int(d.get("skip_count", 0)),
        recent_30d_success_rate=float(d.get("recent_30d_success_rate", 0.0)),
        recent_7d_success_rate=float(d.get("recent_7d_success_rate", 0.0)),
        avg_execution_time_ms=float(d.get("avg_execution_time_ms", 0.0)),
        last_used=_parse_datetime(d.get("last_used")),
        last_success=_parse_datetime(d.get("last_success")),
        last_used_round=int(d.get("last_used_round", -1)),
        score=float(d.get("score", 0.5)),
        contexts_success=d.get("contexts_success", []),
        contexts_fail=d.get("contexts_fail", []),
    )
