#!/usr/bin/env python3
"""
SQLite Audit Database for Agentic AI

Stores agent actions in SQLite for fast querying.

Why SQLite?
- Zero configuration (single file)
- Fast indexed queries across millions of records
- Works everywhere Python works
- Complements JSONL (which is append-only and grep-friendly)

The database schema mirrors the JSONL log format, with indexes on
timestamp, agent_id, session_id, action_type, and security_decision
for efficient forensic queries.
"""

import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict
import os
import hashlib

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_actions (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    session_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    tool_name TEXT,
    tool_input TEXT,
    tool_output TEXT,
    security_decision TEXT,
    security_reason TEXT,
    machine TEXT NOT NULL,
    created_at INTEGER DEFAULT (strftime('%s', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_timestamp ON agent_actions(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_agent ON agent_actions(agent_id);
CREATE INDEX IF NOT EXISTS idx_session ON agent_actions(session_id);
CREATE INDEX IF NOT EXISTS idx_action_type ON agent_actions(action_type);
CREATE INDEX IF NOT EXISTS idx_security ON agent_actions(security_decision);
"""


class AuditDatabase:
    """SQLite database for agent action auditing."""

    def __init__(self, db_path: str = None) -> None:
        self.db_path = db_path or os.environ.get("AUDIT_DB_PATH", "./audit.sqlite")
        self.machine = os.environ.get("HOSTNAME", "unknown")
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema."""
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.commit()
        conn.close()

    def _generate_id(self, session_id: str, timestamp: str) -> str:
        """
        Generate stable ID for an action.

        Uses SHA-256 truncated to 32 hex chars (128 bits). This provides:
        - ~2^64 operations before 50% collision probability (birthday bound)
        - Sufficient for audit logs (not cryptographic security)
        - Matches common ID length conventions (UUID-like)

        Full 64-char SHA-256 would be overkill for IDs and waste storage.
        """
        return hashlib.sha256(f"{session_id}-{timestamp}".encode()).hexdigest()[:32]

    def insert(
        self,
        session_id: str,
        agent_id: str,
        action_type: str,
        tool_name: Optional[str] = None,
        tool_input: Optional[dict] = None,
        tool_output: Optional[str] = None,
        security_decision: Optional[str] = None,
        security_reason: Optional[str] = None
    ) -> str:
        """Insert an agent action."""
        timestamp = datetime.now(timezone.utc).isoformat()
        action_id = self._generate_id(session_id, timestamp)

        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR REPLACE INTO agent_actions (
                id, timestamp, session_id, agent_id, action_type,
                tool_name, tool_input, tool_output,
                security_decision, security_reason, machine
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            action_id,
            timestamp,
            session_id,
            agent_id,
            action_type,
            tool_name,
            json.dumps(tool_input) if tool_input else None,
            tool_output[:1000] if tool_output else None,  # Truncate
            security_decision,
            security_reason,
            self.machine
        ))
        conn.commit()
        conn.close()
        return action_id

    def query_by_agent(self, agent_id: str, limit: int = 100) -> List[Dict]:
        """Query actions by agent ID."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("""
            SELECT * FROM agent_actions
            WHERE agent_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (agent_id, limit))
        results = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return results

    def query_by_session(self, session_id: str) -> List[Dict]:
        """Query all actions in a session."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("""
            SELECT * FROM agent_actions
            WHERE session_id = ?
            ORDER BY timestamp ASC
        """, (session_id,))
        results = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return results

    def query_blocked(self, hours: int = 24) -> List[Dict]:
        """Query blocked actions in last N hours."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("""
            SELECT * FROM agent_actions
            WHERE security_decision = 'blocked'
            AND timestamp > datetime('now', ?)
            ORDER BY timestamp DESC
        """, (f"-{hours} hours",))
        results = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return results

    def get_tool_distribution(self, agent_id: str, days: int = 7) -> Dict[str, int]:
        """Get tool usage distribution for drift baseline."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute("""
            SELECT tool_name, COUNT(*) as count
            FROM agent_actions
            WHERE agent_id = ?
            AND timestamp > datetime('now', ?)
            AND tool_name IS NOT NULL
            GROUP BY tool_name
            ORDER BY count DESC
        """, (agent_id, f"-{days} days"))
        results = {row[0]: row[1] for row in cursor.fetchall()}
        conn.close()
        return results


if __name__ == "__main__":
    # Demo
    db = AuditDatabase("./demo_audit.sqlite")

    # Insert some actions
    db.insert(
        session_id="session-001",
        agent_id="agent-001",
        action_type="tool_call",
        tool_name="read_file",
        tool_input={"path": "/tmp/test.txt"},
        security_decision="allowed"
    )

    db.insert(
        session_id="session-001",
        agent_id="agent-001",
        action_type="tool_call",
        tool_name="bash",
        tool_input={"command": "rm -rf /"},
        security_decision="blocked",
        security_reason="Catastrophic command"
    )

    # Query
    print("Blocked actions:", db.query_blocked())
    print("Tool distribution:", db.get_tool_distribution("agent-001"))
