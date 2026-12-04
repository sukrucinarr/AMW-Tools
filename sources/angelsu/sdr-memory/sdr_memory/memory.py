"""MemoryStore (SQLite persistence) and MemoryDaemon (action handler)."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from sdr_memory.salience import is_salient
from sdr_memory.sdr import SDR_BITS, pack_bits, sdr_from_text, unpack_bits, hamming_distance


def _ts() -> float:
    return time.time()


def normalize_text(text: str, max_chars: int = 2500) -> str:
    """Collapse whitespace, strip nulls, and truncate to ``max_chars``."""
    text = " ".join(text.replace("\x00", " ").split())
    if len(text) > max_chars:
        text = text[:max_chars] + " …[TRUNCATED]"
    return text


@dataclass
class MemoryRow:
    """A single memory record as returned by the store."""

    id: int
    text: str
    bitvec: bytes
    active_bits: int
    metadata: dict[str, Any]
    created_ts: float
    updated_ts: float


class MemoryStore:
    """SQLite-backed memory store with SDR-based retrieval.

    Usage::

        store = MemoryStore(Path("my_memory.db"))
        store.store("database connection pool exhausted on prod", {"session": "abc"})
        rows = store.all_rows()
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              text TEXT NOT NULL,
              bitvec BLOB NOT NULL,
              active_bits INTEGER NOT NULL,
              metadata_json TEXT NOT NULL,
              created_ts REAL NOT NULL,
              updated_ts REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_memories_created_ts ON memories(created_ts);
            """
        )
        self.conn.commit()

    def store(self, text: str, metadata: dict[str, Any] | None = None) -> int:
        """Store a memory. Returns the new row ID."""
        metadata = metadata or {}
        text = normalize_text(text)
        bits = sdr_from_text(text)
        blob = pack_bits(bits)
        now = _ts()
        cur = self.conn.execute(
            """
            INSERT INTO memories(text, bitvec, active_bits, metadata_json, created_ts, updated_ts)
            VALUES(?, ?, ?, ?, ?, ?)
            """,
            (text, blob, int(bits.sum()), json.dumps(metadata, ensure_ascii=False), now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def all_rows(self) -> list[MemoryRow]:
        """Return all stored memories."""
        rows = self.conn.execute(
            "SELECT id, text, bitvec, active_bits, metadata_json, created_ts, updated_ts FROM memories"
        ).fetchall()
        out: list[MemoryRow] = []
        for r in rows:
            out.append(
                MemoryRow(
                    id=int(r["id"]),
                    text=str(r["text"]),
                    bitvec=bytes(r["bitvec"]),
                    active_bits=int(r["active_bits"]),
                    metadata=json.loads(r["metadata_json"]),
                    created_ts=float(r["created_ts"]),
                    updated_ts=float(r["updated_ts"]),
                )
            )
        return out

    def query(self, text: str, limit: int = 5) -> list[dict[str, Any]]:
        """Query memories by similarity. Returns a list of dicts with score, text, metadata."""
        q = normalize_text(text)
        if not q:
            return []
        q_bits = sdr_from_text(q)
        rows = self.all_rows()
        scored: list[dict[str, Any]] = []
        for row in rows:
            m_bits = unpack_bits(row.bitvec)
            dist = hamming_distance(q_bits, m_bits)
            score = 1.0 - (dist / SDR_BITS)
            scored.append({
                "id": row.id,
                "score": round(float(score), 6),
                "text": row.text,
                "metadata": row.metadata,
            })
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:max(1, limit)]

    def count(self) -> int:
        """Return total number of stored memories."""
        return int(self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])


class MemoryDaemon:
    """Action handler that wraps a MemoryStore for daemon-style operation.

    Supported actions: ``ping``, ``stats``, ``store``, ``query``.
    """

    def __init__(self, db_path: Path) -> None:
        self.store = MemoryStore(db_path)

    def handle(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process a single JSON payload and return a response dict."""
        action = payload.get("action")
        if action == "ping":
            return {"ok": True, "action": "pong", "ts": _ts()}
        if action == "stats":
            return {"ok": True, "count": self.store.count(), "ts": _ts()}
        if action == "store":
            text = normalize_text(str(payload.get("text", "")))
            metadata = payload.get("metadata") or {}
            if not isinstance(metadata, dict):
                metadata = {"raw_metadata": metadata}
            salient, reason = is_salient(text)
            if not salient:
                return {"ok": False, "status": "rejected", "reason": reason}
            mem_id = self.store.store(text, metadata)
            return {"ok": True, "status": "stored", "id": mem_id, "reason": reason}
        if action == "query":
            q = normalize_text(str(payload.get("text", "")))
            limit = int(payload.get("limit", 5))
            if not q:
                return {"ok": False, "error": "empty_query"}
            q_bits = sdr_from_text(q)
            rows = self.store.all_rows()
            scored: list[dict[str, Any]] = []
            for row in rows:
                m_bits = unpack_bits(row.bitvec)
                dist = hamming_distance(q_bits, m_bits)
                score = 1.0 - (dist / SDR_BITS)
                scored.append(
                    {
                        "id": row.id,
                        "score": round(float(score), 6),
                        "hamming_distance": dist,
                        "text": row.text,
                        "metadata": row.metadata,
                        "created_ts": row.created_ts,
                    }
                )
            scored.sort(key=lambda x: x["score"], reverse=True)
            return {
                "ok": True,
                "query": q,
                "count": len(scored),
                "results": scored[: max(1, limit)],
            }
        return {"ok": False, "error": f"unknown_action:{action}"}
