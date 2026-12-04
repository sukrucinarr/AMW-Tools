#!/usr/bin/env python3
"""
BeforeTool Hook for Gemini CLI

Intercepts tool calls BEFORE execution. Outputs JSON decision to stdout.

Key difference from Claude Code: Uses JSON output instead of exit codes.
- {"decision": "allow"} - Let the tool run
- {"decision": "deny", "reason": "..."} - Block execution
"""

import json
import sys
import re
from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path.home() / ".gemini" / "hook_audit.log"

# Subset of security patterns - see claude/pre_tool_call.py for full list
# Note: Prompt injection patterns intentionally excluded - regex is trivially bypassed.
# Use ML-based detection or architectural controls instead.
BLOCK_PATTERNS = [
    (r"rm\s+(-rf?|--recursive)\s+[\/~]", "catastrophic_delete"),
    (r"rm\s+(-rf?|--recursive)\s+\*", "catastrophic_delete"),
    (r"bash\s+-i\s+>&\s*/dev/tcp", "reverse_shell"),
    (r"curl.*\|\s*(ba)?sh", "remote_code_execution"),
]


def log_event(event_type: str, details: dict) -> None:
    """Append to audit log. Use stderr for debug output."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        **details
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def check_tool_call(data: dict) -> dict:
    """Check tool call against security patterns."""
    tool_name = data.get("tool_name", "unknown")
    tool_input = data.get("tool_input", {})

    # Extract command if present
    text_to_check = json.dumps(tool_input).lower()
    if isinstance(tool_input, dict) and "command" in tool_input:
        text_to_check += " " + tool_input["command"].lower()

    for pattern, category in BLOCK_PATTERNS:
        if re.search(pattern, text_to_check, re.IGNORECASE):
            log_event("blocked", {"tool": tool_name, "category": category})
            return {
                "decision": "deny",
                "reason": f"Blocked: {category} pattern detected"
            }

    log_event("allowed", {"tool": tool_name})
    return {"decision": "allow"}


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        result = check_tool_call(data)
        print(json.dumps(result))
    except Exception as e:
        # Fail closed - block on error
        print(json.dumps({"decision": "deny", "reason": f"Hook error: {e}"}))
