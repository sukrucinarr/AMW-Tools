#!/usr/bin/env python3
"""
Git-Based Audit Sync for Cross-Machine Synchronization

Synchronizes audit logs and SQLite databases across machines using git.
Adapted from Maive's stop-hook.ts git sync patterns.

OWASP Threats: T8 (Repudiation), T13 (Rogue Agents)
- T8: Ensures audit logs are backed up and available for forensics
- T13: Cross-machine visibility into agent behavior

Usage:
    python audit_sync.py push      # Push local changes to remote
    python audit_sync.py pull      # Pull remote changes to local
    python audit_sync.py status    # Show sync status
    python audit_sync.py merge     # Merge pulled JSONL files, reimport to SQLite

Design:
    - JSONL files: Append-only, merge by concatenating and deduplicating by ID
    - SQLite: Export to JSONL for sync, reimport after pull
    - Uses subprocess with list args (no shell) for security
"""

import subprocess
import json
import hashlib
import os
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional


def run_git(args: list[str], cwd: str) -> tuple[int, str, str]:
    """
    Run a git command safely (no shell interpolation).

    Returns (exit_code, stdout, stderr).
    Using subprocess with list args is equivalent to execFile() - safe from injection.
    """
    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Git command timed out"
    except Exception as e:
        return 1, "", str(e)


def get_audit_dir() -> Path:
    """Get the audit logs directory."""
    return Path(os.environ.get("AUDIT_LOG_DIR", "./audit_logs"))


def get_db_path() -> Path:
    """Get the SQLite database path."""
    return Path(os.environ.get("AUDIT_DB_PATH", "./audit.sqlite"))


def get_repo_root() -> Optional[Path]:
    """Get the git repository root, or None if not in a repo."""
    code, stdout, _ = run_git(["rev-parse", "--show-toplevel"], ".")
    if code == 0:
        return Path(stdout.strip())
    return None


def get_machine_name() -> str:
    """Get machine identifier."""
    import socket
    return os.environ.get("HOSTNAME", socket.gethostname())


# ----------------------------------------------------------------------------
# JSONL Merge Logic
# ----------------------------------------------------------------------------

def extract_entry_id(entry: dict) -> str:
    """
    Extract or generate a unique ID for an audit entry.

    If entry has 'id' field, use that. Otherwise, generate from
    session_id + timestamp (same logic as audit_db.py).
    """
    if "id" in entry:
        return entry["id"]

    # Generate ID from session_id + timestamp (matches audit_db.py)
    session_id = entry.get("session_id", "unknown")
    timestamp = entry.get("timestamp", datetime.now(timezone.utc).isoformat())
    return hashlib.sha256(f"{session_id}-{timestamp}".encode()).hexdigest()[:32]


def merge_jsonl_files(directory: Path) -> int:
    """
    Merge all JSONL files in directory, deduplicate by ID.

    Returns count of unique entries after merge.

    Strategy:
    - Read all *.jsonl files
    - Dedupe by entry ID (first occurrence wins - audit logs are immutable)
    - Write back to each daily file with only its entries (preserves structure)
    """
    seen_ids: set[str] = set()
    entries_by_date: dict[str, list[dict]] = {}
    duplicates_removed = 0

    # Collect all entries from all JSONL files
    for jsonl_file in sorted(directory.glob("*.jsonl")):
        date_key = jsonl_file.stem  # e.g., "2026-01-14_audit"

        if date_key not in entries_by_date:
            entries_by_date[date_key] = []

        with open(jsonl_file, "r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    entry_id = extract_entry_id(entry)

                    if entry_id not in seen_ids:
                        seen_ids.add(entry_id)
                        entries_by_date[date_key].append(entry)
                    else:
                        duplicates_removed += 1
                except json.JSONDecodeError:
                    # Keep malformed lines (might be partial writes)
                    entries_by_date[date_key].append({"_raw": line})

    # Write back deduplicated entries
    for date_key, entries in entries_by_date.items():
        if entries:
            jsonl_file = directory / f"{date_key}.jsonl"
            with open(jsonl_file, "w") as f:
                for entry in entries:
                    if "_raw" in entry:
                        f.write(entry["_raw"] + "\n")
                    else:
                        f.write(json.dumps(entry) + "\n")

    if duplicates_removed > 0:
        print(f"  Removed {duplicates_removed} duplicate entries")

    return len(seen_ids)


# ----------------------------------------------------------------------------
# SQLite Sync (export/reimport pattern)
# ----------------------------------------------------------------------------

def export_sqlite_to_jsonl(db_path: Path, output_path: Path) -> int:
    """
    Export SQLite audit database to JSONL for sync.

    Returns count of exported entries.
    """
    if not db_path.exists():
        return 0

    import sqlite3
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    cursor = conn.execute("SELECT * FROM agent_actions ORDER BY timestamp")
    rows = cursor.fetchall()

    with open(output_path, "w") as f:
        for row in rows:
            entry = dict(row)
            f.write(json.dumps(entry) + "\n")

    conn.close()
    return len(rows)


def import_jsonl_to_sqlite(jsonl_path: Path, db_path: Path) -> int:
    """
    Import JSONL file into SQLite database.

    Uses INSERT OR IGNORE to avoid duplicates.
    Returns count of imported entries.
    """
    if not jsonl_path.exists():
        return 0

    import sqlite3

    # Create/open database
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode = WAL")

    # Create table if needed (matches audit_db.py schema)
    conn.execute("""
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
        )
    """)

    imported = 0
    with open(jsonl_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                entry_id = extract_entry_id(entry)

                conn.execute("""
                    INSERT OR IGNORE INTO agent_actions (
                        id, timestamp, session_id, agent_id, action_type,
                        tool_name, tool_input, tool_output,
                        security_decision, security_reason, machine
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    entry_id,
                    entry.get("timestamp", ""),
                    entry.get("session_id", ""),
                    entry.get("agent_id", ""),
                    entry.get("action_type", entry.get("event_type", "")),
                    entry.get("tool_name"),
                    entry.get("tool_input"),
                    entry.get("tool_output"),
                    entry.get("security_decision"),
                    entry.get("security_reason"),
                    entry.get("machine", get_machine_name())
                ))
                imported += 1
            except (json.JSONDecodeError, sqlite3.Error):
                continue

    conn.commit()
    conn.close()
    return imported


# ----------------------------------------------------------------------------
# CLI Commands
# ----------------------------------------------------------------------------

def cmd_status() -> int:
    """Show sync status."""
    repo_root = get_repo_root()
    audit_dir = get_audit_dir()
    db_path = get_db_path()

    print("=== Audit Sync Status ===\n")

    # Git status
    if repo_root:
        print(f"Repository: {repo_root}")
        code, stdout, _ = run_git(["status", "--porcelain"], str(repo_root))
        if code == 0:
            changes = [l for l in stdout.strip().split("\n") if l.strip()]
            audit_changes = [c for c in changes if "audit" in c.lower()]
            if audit_changes:
                print(f"  Uncommitted audit changes: {len(audit_changes)}")
                for c in audit_changes[:5]:
                    print(f"    {c}")
            else:
                print("  No uncommitted audit changes")
        else:
            print("  Unable to get git status")

        # Remote status
        code, stdout, _ = run_git(["rev-list", "--count", "@{u}..HEAD"], str(repo_root))
        if code == 0 and stdout.strip():
            ahead = int(stdout.strip())
            if ahead > 0:
                print(f"  Local is {ahead} commit(s) ahead of remote")

        code, stdout, _ = run_git(["rev-list", "--count", "HEAD..@{u}"], str(repo_root))
        if code == 0 and stdout.strip():
            behind = int(stdout.strip())
            if behind > 0:
                print(f"  Local is {behind} commit(s) behind remote")
    else:
        print("Repository: Not in a git repository")

    print()

    # JSONL files
    if audit_dir.exists():
        jsonl_files = list(audit_dir.glob("*.jsonl"))
        total_entries = 0
        for f in jsonl_files:
            with open(f, "r") as fh:
                total_entries += sum(1 for _ in fh)
        print(f"JSONL logs: {audit_dir}")
        print(f"  Files: {len(jsonl_files)}")
        print(f"  Total entries: {total_entries}")
    else:
        print(f"JSONL logs: {audit_dir} (not found)")

    print()

    # SQLite database
    if db_path.exists():
        import sqlite3
        try:
            conn = sqlite3.connect(str(db_path))
            cursor = conn.execute("SELECT COUNT(*) FROM agent_actions")
            count = cursor.fetchone()[0]
            cursor = conn.execute("SELECT DISTINCT machine FROM agent_actions")
            machines = [r[0] for r in cursor.fetchall()]
            conn.close()
            print(f"SQLite database: {db_path}")
            print(f"  Total actions: {count}")
            print(f"  Machines: {', '.join(machines) if machines else 'none'}")
        except sqlite3.Error as e:
            print(f"SQLite database: {db_path} (error: {e})")
    else:
        print(f"SQLite database: {db_path} (not found)")

    return 0


def cmd_push() -> int:
    """Push local audit changes to remote."""
    repo_root = get_repo_root()
    if not repo_root:
        print("Error: Not in a git repository")
        return 1

    audit_dir = get_audit_dir()
    db_path = get_db_path()
    machine = get_machine_name()

    print(f"=== Pushing audit logs from {machine} ===\n")

    # Export SQLite to JSONL for sync (if database exists)
    if db_path.exists():
        export_path = audit_dir / f"_db_export_{machine}.jsonl"
        audit_dir.mkdir(parents=True, exist_ok=True)
        count = export_sqlite_to_jsonl(db_path, export_path)
        print(f"Exported {count} entries from SQLite to {export_path.name}")

    # Add audit files
    if audit_dir.exists():
        code, _, stderr = run_git(["add", str(audit_dir)], str(repo_root))
        if code != 0:
            print(f"Warning: git add failed: {stderr}")

    # Add database (but prefer JSONL export for merging)
    if db_path.exists():
        code, _, stderr = run_git(["add", str(db_path)], str(repo_root))
        if code != 0:
            print(f"Warning: git add db failed: {stderr}")

    # Commit
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    commit_msg = f"audit: sync from {machine} at {timestamp}"
    code, _, stderr = run_git(["commit", "-m", commit_msg, "--allow-empty"], str(repo_root))
    if code != 0 and "nothing to commit" not in stderr:
        print(f"Warning: git commit failed: {stderr}")

    # Pull with rebase (to handle concurrent pushes)
    print("Pulling remote changes...")
    code, _, stderr = run_git(["pull", "--rebase", "origin", "HEAD"], str(repo_root))
    if code != 0:
        print(f"Warning: git pull failed: {stderr}")
        print("  You may need to resolve conflicts manually")
        return 1

    # Push
    print("Pushing to remote...")
    code, _, stderr = run_git(["push", "origin", "HEAD"], str(repo_root))
    if code != 0:
        print(f"Error: git push failed: {stderr}")
        return 1

    print("\nPush complete!")

    # Cleanup: Remove old export files after successful push
    if audit_dir.exists():
        for export_file in audit_dir.glob("_db_export_*.jsonl"):
            try:
                export_file.unlink()
                print(f"Cleaned up: {export_file.name}")
            except OSError:
                pass  # Best effort cleanup

    return 0


def cmd_pull() -> int:
    """Pull remote audit changes to local."""
    repo_root = get_repo_root()
    if not repo_root:
        print("Error: Not in a git repository")
        return 1

    print("=== Pulling audit logs from remote ===\n")

    # Pull
    code, stdout, stderr = run_git(["pull", "origin", "HEAD"], str(repo_root))
    if code != 0:
        print(f"Error: git pull failed: {stderr}")
        return 1

    if "Already up to date" in stdout:
        print("Already up to date")
    else:
        print("Pull complete!")
        print("\nRun 'python audit_sync.py merge' to merge JSONL files and reimport to SQLite")

    return 0


def cmd_merge() -> int:
    """Merge JSONL files and reimport to SQLite."""
    audit_dir = get_audit_dir()
    db_path = get_db_path()

    print("=== Merging audit logs ===\n")

    if not audit_dir.exists():
        print(f"No audit directory found at {audit_dir}")
        return 1

    # Merge JSONL files (deduplicate)
    print(f"Merging JSONL files in {audit_dir}...")
    unique_count = merge_jsonl_files(audit_dir)
    print(f"  {unique_count} unique entries after merge")

    # Reimport all JSONL to SQLite
    print(f"\nReimporting to SQLite at {db_path}...")
    total_imported = 0
    for jsonl_file in sorted(audit_dir.glob("*.jsonl")):
        if jsonl_file.name.startswith("_"):
            continue  # Skip export files
        count = import_jsonl_to_sqlite(jsonl_file, db_path)
        if count > 0:
            print(f"  {jsonl_file.name}: {count} entries")
            total_imported += count

    # Also import any DB exports from other machines
    for export_file in audit_dir.glob("_db_export_*.jsonl"):
        count = import_jsonl_to_sqlite(export_file, db_path)
        if count > 0:
            print(f"  {export_file.name}: {count} entries")
            total_imported += count

    print(f"\nMerge complete! SQLite now has data from all machines.")
    return 0


def main() -> int:
    """CLI entry point."""
    if len(sys.argv) < 2:
        print(__doc__)
        print("\nCommands:")
        print("  push    - Push local audit logs to remote")
        print("  pull    - Pull remote audit logs to local")
        print("  merge   - Merge JSONL files and reimport to SQLite")
        print("  status  - Show sync status")
        return 1

    command = sys.argv[1].lower()

    if command == "push":
        return cmd_push()
    elif command == "pull":
        return cmd_pull()
    elif command == "merge":
        return cmd_merge()
    elif command == "status":
        return cmd_status()
    else:
        print(f"Unknown command: {command}")
        print("Use: push, pull, merge, or status")
        return 1


if __name__ == "__main__":
    sys.exit(main())
