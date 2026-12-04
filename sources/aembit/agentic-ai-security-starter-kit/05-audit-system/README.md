# Audit System

SQLite + JSONL logging system for agent action auditing.

**Threats addressed:** Forensic Blindness, Log Tampering, Compliance Gaps

> **Starting point, not production-ready.** Production systems would ship logs to centralized platforms (Splunk, Datadog, etc.) with retention policies and compliance controls.

---

## What This Helps Prevent

When something goes wrong with an agent, the first question is "what happened?" Without audit logs, you're blind - no way to reconstruct what the agent did, when, or why.

**Example scenario:** An agent is suspected of leaking data, but there's no record of what tools it called or what outputs it received. You can't investigate, can't prove what happened, and can't demonstrate compliance.

Audit logging creates an immutable record of agent actions that survives after the fact - for forensics, compliance, and understanding failures.

---

## Files

| File | Purpose |
|------|---------|
| `audit_logger.py` | Append-only JSONL logging |
| `audit_db.py` | SQLite storage with indexes |
| `audit_query.py` | CLI for forensics queries |
| `audit_sync.py` | Git-based sync for cross-machine synchronization |

---

## Requirements

- Python 3.11+

---

## Quick Start

```bash
# Log some actions
python audit_logger.py

# Query blocked actions
python audit_query.py blocked --hours 24

# Show agent activity
python audit_query.py agent agent-001
```

---

## What It Does

Every action an agent takes should be logged for later analysis. This system provides:

- **Append-only JSONL** - Daily log files that can't be modified, only appended
- **SQLite database** - Indexed storage for fast querying across all logs
- **Forensics CLI** - Answer questions like "what did agent X do?" or "what got blocked?"

Why both JSONL and SQLite? JSONL is simple, portable, and easily grep-able. SQLite gives you fast queries across millions of records. Use both.

**Key principle:** Never delete or modify audit logs. Append only. If something is wrong, log a correction; don't edit the original.

### JSONL Log Format

```json
{"timestamp": "2026-01-14T22:30:00", "event_type": "tool_call", "agent_id": "agent-001", "tool_name": "bash", "security_decision": "blocked"}
```

Logs are:
- **Append-only** - No modifications or deletions
- **Daily files** - `YYYY-MM-DD_audit.jsonl`
- **Truncated** - Long inputs/outputs capped at 1000 chars

### Database Schema

```sql
CREATE TABLE agent_actions (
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
    created_at INTEGER
);
```

Indexed on: timestamp, agent_id, session_id, action_type, security_decision

### SQLite WAL Mode

> **Warning:** Never commit WAL files to git. The `*.sqlite-wal` and `*.sqlite-shm` files are temporary and machine-specific. Committing them causes database corruption on other machines.

The audit database uses WAL (Write-Ahead Logging) mode for performance. The `.gitignore` excludes these files, but if you need to share the database state:

1. Close all connections to the database
2. Run `PRAGMA wal_checkpoint(TRUNCATE);` to merge WAL into main file
3. Then commit only the `.sqlite` file

---

## Common Forensics Queries

When investigating an incident, here are queries for common questions:

```bash
# What did agent X do in the last 24 hours?
python audit_query.py agent agent-001 --hours 24

# What got blocked today?
python audit_query.py blocked --hours 24

# Show all bash commands from a specific session
python audit_query.py session session-abc --tool bash

# Find all actions on sensitive paths
python audit_query.py search "credentials"
```

**SQL examples** (for direct database queries):

```sql
-- What tools did this agent use, and how often?
SELECT tool_name, COUNT(*) as count
FROM agent_actions
WHERE agent_id = 'agent-001'
GROUP BY tool_name
ORDER BY count DESC;

-- Timeline of blocked actions
SELECT timestamp, agent_id, tool_name, security_reason
FROM agent_actions
WHERE security_decision = 'blocked'
ORDER BY timestamp DESC
LIMIT 50;

-- Find suspicious activity: agents using tools they rarely use
SELECT agent_id, tool_name, COUNT(*) as uses
FROM agent_actions
WHERE timestamp > datetime('now', '-7 days')
GROUP BY agent_id, tool_name
HAVING uses < 3
ORDER BY agent_id;
```

---

## Integration

```python
from audit_logger import get_logger
from audit_db import AuditDatabase

logger = get_logger()
db = AuditDatabase()

logger.log_tool_call(
    agent_id="agent-001",
    session_id="session-abc",
    tool_name="bash",
    tool_input={"command": "ls"},
    decision="allowed"
)
```

---

## Related

- [Hooks System](../02-hooks/) - Log security decisions from hook execution
- [Drift Detection](../06-drift-detection/) - Uses audit data to detect behavioral drift
