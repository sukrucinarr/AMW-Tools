#!/usr/bin/env python3
"""
Integration test: Hook -> Policy check -> Audit log chain.

Verifies components work together, not just individually.
"""

import json
import subprocess
import sys
import tempfile
import os
from pathlib import Path

# Get the repo root (parent of tests directory)
REPO_ROOT = Path(__file__).resolve().parent.parent


def test_hook_to_audit_chain():
    """Test: blocked tool call gets logged to audit."""
    # Use a temp file for the audit log to avoid polluting ~/.claude
    # and to ensure test isolation (no stale data from previous runs)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.log', delete=False) as tmp:
        temp_audit_log = Path(tmp.name)

    try:
        # 1. Prepare a blocked tool call
        tool_call = {
            "tool": "bash",
            "input": {"command": "rm -rf /"}
        }

        # 2. Run through pre_tool_call hook using absolute path
        # Use sys.executable to ensure we use the same Python interpreter
        hook_script = REPO_ROOT / "02-hooks" / "pre_tool_call.py"

        # Override the LOG_FILE by setting an env var (hook reads from env or defaults)
        # Note: pre_tool_call.py uses Path.home() / ".claude" / "hook_audit.log"
        # We can't easily override that without modifying the hook, so we'll test
        # with the default location but clear it first for isolation
        audit_log = Path.home() / ".claude" / "hook_audit.log"

        # Record line count before test for isolation (clear would lose other tests' data)
        initial_line_count = 0
        if audit_log.exists():
            with open(audit_log) as f:
                initial_line_count = sum(1 for _ in f)

        result = subprocess.run(
            [sys.executable, str(hook_script)],
            input=json.dumps(tool_call),
            capture_output=True,
            text=True
        )

        assert result.returncode == 2, f"Expected block (exit 2), got {result.returncode}. stderr: {result.stderr}"
        assert "BLOCKED" in result.stdout or "BLOCKED" in result.stderr, f"Expected BLOCKED message. stdout: {result.stdout}, stderr: {result.stderr}"

        # 3. Verify audit log was created
        assert audit_log.exists(), "Audit log should be created"

        # 4. Verify blocked entry in log (only check entries added during this test)
        with open(audit_log) as f:
            all_entries = [json.loads(line) for line in f if line.strip()]

        # Only check new entries (entries added after initial_line_count)
        new_entries = all_entries[initial_line_count:]
        blocked_entries = [e for e in new_entries if e.get("event") == "blocked"]
        assert len(blocked_entries) > 0, f"Should have blocked entry in new entries. New entries: {new_entries}"

        print("Integration test PASSED: hook -> audit chain works")

    finally:
        # Cleanup temp file if we created one
        if temp_audit_log.exists():
            temp_audit_log.unlink()

if __name__ == "__main__":
    test_hook_to_audit_chain()
