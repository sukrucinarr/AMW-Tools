"""SQLite persistence for DocPilot conversations and turns."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
from typing import Any

_NVDA_PASSAGE = (
    "Revenue for fiscal year 2026 was $215.9 billion, up 65% from a year ago.\n"
    "Data Center revenue for fiscal year 2026 was up 68% from a year ago. "
    "The strong year-on-year growth was driven by the major platform shifts – accelerated computing and AI.\n"
    "Gaming revenue for fiscal year 2026 was up 41% from a year ago, driven by strong Blackwell demand. "
    "We expect supply constraints to be a headwind to Gaming in the first quarter of fiscal 2027 and beyond.\n"
    "Professional Visualization revenue for fiscal year 2026 was up 70% from a year ago, driven by "
    "exceptional demand for Blackwell as well as the launch of our new DGX Spark.\n"
    "Automotive revenue for fiscal year 2026 was up 39% from a year ago, driven by continued adoption "
    "of our self-driving platforms."
)

SAMPLE_CONVERSATIONS: list[dict[str, Any]] = [
    {
        "id": "nvidia-revenue",
        "title": "What was NVIDIA's total revenue in fiscal 2026?",
        "group": "Today",
        "turns": [
            {
                "kind": "user",
                "id": "nv-q",
                "text": "What was NVIDIA's total revenue in fiscal 2026?",
                "time": "14:31",
            },
            {
                "kind": "assistant",
                "id": "nv-a",
                "time": "14:32",
                "question": "What was NVIDIA's total revenue in fiscal 2026?",
                "mode": "rag",
                "status": "done",
                "steps": [],
                "partial": "",
                "error": None,
                "answer": {
                    "text": "NVIDIA's total revenue in fiscal year 2026 was $215.9 billion [1].",
                    "citations": [
                        {
                            "index": 1,
                            "chunkId": "NVDA-2026-7-0012",
                            "ticker": "NVDA",
                            "fiscalYear": 2026,
                            "item": "7",
                            "text": _NVDA_PASSAGE,
                            "url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm",
                        }
                    ],
                    "grounded": True,
                    "latencyMs": 4882,
                    "costUsd": 0.00020715,
                    "mode": "rag",
                    "trace": ["Retrieved 5 chunks", "Generated cited answer"],
                },
            },
        ],
    },
    {
        "id": "tesla-refusal",
        "title": "What is Tesla's CEO's favorite breakfast food?",
        "group": "Today",
        "turns": [
            {
                "kind": "user",
                "id": "tc-q",
                "text": "What is Tesla's CEO's favorite breakfast food?",
                "time": "11:04",
            },
            {
                "kind": "assistant",
                "id": "tc-a",
                "time": "11:04",
                "question": "What is Tesla's CEO's favorite breakfast food?",
                "mode": "rag",
                "status": "done",
                "steps": [],
                "partial": "",
                "error": None,
                "answer": {
                    "text": "I couldn't find this in the filings.",
                    "citations": [],
                    "grounded": True,
                    "latencyMs": 4709,
                    "costUsd": 0.00019365,
                    "mode": "rag",
                    "trace": ["Retrieved 5 chunks", "Generated cited answer"],
                },
            },
        ],
    },
]


class ChatStore:
    """Thread-safe per-call SQLite store for conversations and message turns."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self) -> None:
        """Create schema if missing and seed the 2 sample conversations on first run."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    group_label TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    time TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_turns_conv_pos
                    ON turns (conversation_id, position);
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            if count == 0:
                now = time.time()
                for offset, sample in enumerate(reversed(SAMPLE_CONVERSATIONS)):
                    self._upsert_in_tx(conn, sample, timestamp=now - (len(SAMPLE_CONVERSATIONS) - offset) * 0.001)

    def list_conversations(self) -> list[dict[str, Any]]:
        """Return all stored conversations ordered newest-updated first."""
        with self._connect() as conn:
            conv_rows = conn.execute(
                "SELECT id, title, group_label FROM conversations ORDER BY updated_at DESC"
            ).fetchall()
            turn_rows = conn.execute(
                "SELECT conversation_id, payload_json FROM turns ORDER BY position ASC"
            ).fetchall()

        turns_by_conv: dict[str, list[dict[str, Any]]] = {}
        for row in turn_rows:
            turns_by_conv.setdefault(row["conversation_id"], []).append(
                json.loads(row["payload_json"])
            )

        return [
            {
                "id": row["id"],
                "title": row["title"],
                "group": row["group_label"],
                "turns": turns_by_conv.get(row["id"], []),
            }
            for row in conv_rows
        ]

    def save_conversation(self, conversation: dict[str, Any]) -> None:
        """Insert or update a conversation and replace its turns atomically."""
        with self._connect() as conn:
            self._upsert_in_tx(conn, conversation, timestamp=time.time())

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation by ID. Returns True if a row was deleted."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            return cur.rowcount > 0

    @staticmethod
    def _upsert_in_tx(conn: sqlite3.Connection, conversation: dict[str, Any], timestamp: float) -> None:
        conv_id = str(conversation["id"])
        title = str(conversation.get("title") or "New chat")
        group = str(conversation.get("group") or "Today")
        turns = list(conversation.get("turns") or [])

        existing = conn.execute(
            "SELECT created_at FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        created_at = float(existing["created_at"]) if existing else timestamp

        conn.execute(
            """
            INSERT INTO conversations (id, title, group_label, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                group_label = excluded.group_label,
                updated_at = excluded.updated_at
            """,
            (conv_id, title, group, created_at, timestamp),
        )
        conn.execute("DELETE FROM turns WHERE conversation_id = ?", (conv_id,))
        for pos, turn in enumerate(turns):
            conn.execute(
                """
                INSERT INTO turns (id, conversation_id, position, kind, time, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(turn["id"]),
                    conv_id,
                    pos,
                    str(turn["kind"]),
                    str(turn.get("time") or ""),
                    json.dumps(turn),
                ),
            )
