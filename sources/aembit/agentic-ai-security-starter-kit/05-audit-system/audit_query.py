#!/usr/bin/env python3
"""
Audit Query CLI for Agentic AI

Query audit logs and database for forensics and analysis.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from audit_db import AuditDatabase

# Relaxed patterns to allow alphanumeric IDs like "agent-001" and "session-abc"
# Format: lowercase prefix, hyphen, alphanumeric suffix (e.g., "agent-001", "agent-a1b2c3")
AGENT_ID_PATTERN = re.compile(r'^[a-z]+-[a-zA-Z0-9]+$')
SESSION_ID_PATTERN = re.compile(r'^session-[a-zA-Z0-9]+$')


def validate_id(value: str, pattern: re.Pattern, name: str) -> str:
    """
    Validate identifier format.

    Logs a warning and continues if validation fails, rather than raising.
    This prevents demo/test IDs from breaking queries while still flagging
    unexpected formats for investigation.
    """
    if not value or not pattern.match(value):
        print(f"Warning: {name} '{value}' doesn't match expected format", file=sys.stderr)
    return value


def query_blocked(db: AuditDatabase, hours: int) -> None:
    """Show blocked actions."""
    results = db.query_blocked(hours)
    print(f"\n=== Blocked Actions (last {hours} hours) ===\n")
    for r in results:
        print(f"[{r['timestamp']}] {r['agent_id']} - {r['tool_name']}")
        print(f"  Reason: {r['security_reason']}")
        print()


def query_agent(db: AuditDatabase, agent_id: str, limit: int) -> None:
    """Show agent activity."""
    validated_id = validate_id(agent_id, AGENT_ID_PATTERN, "agent_id")
    results = db.query_by_agent(validated_id, limit)
    print(f"\n=== Agent Activity: {agent_id} ===\n")
    for r in results:
        decision = r['security_decision'] or 'N/A'
        print(f"[{r['timestamp']}] {r['tool_name']} ({decision})")


def query_session(db: AuditDatabase, session_id: str) -> None:
    """Show session timeline."""
    validated_id = validate_id(session_id, SESSION_ID_PATTERN, "session_id")
    results = db.query_by_session(validated_id)
    print(f"\n=== Session Timeline: {session_id} ===\n")
    for r in results:
        decision = r['security_decision'] or 'N/A'
        print(f"[{r['timestamp']}] {r['tool_name']} ({decision})")


def show_drift_baseline(db: AuditDatabase, agent_id: str, days: int) -> None:
    """Show tool usage distribution for drift baseline."""
    dist = db.get_tool_distribution(agent_id, days)
    total = sum(dist.values())
    print(f"\n=== Tool Distribution: {agent_id} (last {days} days) ===\n")
    for tool, count in dist.items():
        pct = (count / total * 100) if total > 0 else 0
        print(f"  {tool}: {count} ({pct:.1f}%)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Query audit logs")
    parser.add_argument("--db", default="./audit.sqlite", help="Database path")

    subparsers = parser.add_subparsers(dest="command")

    # blocked command
    blocked_parser = subparsers.add_parser("blocked", help="Show blocked actions")
    blocked_parser.add_argument("--hours", type=int, default=24)

    # agent command
    agent_parser = subparsers.add_parser("agent", help="Show agent activity")
    agent_parser.add_argument("agent_id")
    agent_parser.add_argument("--limit", type=int, default=50)

    # session command
    session_parser = subparsers.add_parser("session", help="Show session timeline")
    session_parser.add_argument("session_id")

    # drift command
    drift_parser = subparsers.add_parser("drift", help="Show drift baseline")
    drift_parser.add_argument("agent_id")
    drift_parser.add_argument("--days", type=int, default=7)

    args = parser.parse_args()
    db = AuditDatabase(args.db)

    if args.command == "blocked":
        query_blocked(db, args.hours)
    elif args.command == "agent":
        query_agent(db, args.agent_id, args.limit)
    elif args.command == "session":
        query_session(db, args.session_id)
    elif args.command == "drift":
        show_drift_baseline(db, args.agent_id, args.days)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
