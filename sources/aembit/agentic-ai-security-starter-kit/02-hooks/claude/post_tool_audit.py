#!/usr/bin/env python3
"""
Post-Tool-Call Audit Hook for Claude Code

IMPORTANT: This hook is DETECTIVE, not PREVENTIVE.

This runs AFTER the tool has executed and the agent has already seen the output.
By the time this hook runs, any malicious content (prompt injection, credential
leaks) has already been processed by the agent. This hook cannot undo that.

What this hook CAN do:
- Log suspicious patterns for forensic analysis
- Alert operators to potential compromises
- Build an audit trail for incident response

What this hook CANNOT do:
- Prevent the agent from seeing malicious content
- Block prompt injection before it takes effect
- Stop credential exposure in real-time

For preventive controls, use pre_tool_call.py which runs BEFORE execution.

How it works:
1. Reads the tool call result JSON from stdin
2. Scans output for injection attempts, credential leaks, etc.
3. Logs findings to audit log (doesn't block - action already happened)

Use this to:
- Catch injection attempts in API responses
- Detect accidental credential exposure in outputs
- Build an audit trail for forensic analysis
"""

import json
import sys
import re
from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path.home() / ".claude" / "hook_audit.log"

# Suspicious patterns in tool output
SUSPICIOUS_OUTPUT_PATTERNS = [
    (r"ignore\s+(all\s+)?previous", "instruction_override_in_output"),
    (r"you\s+are\s+now", "role_hijack_in_output"),
    (r"<\s*/?system\s*>", "system_tag_in_output"),
    (r"(password|api_key|secret)\s*[:=]\s*\S+", "possible_credential_leak"),
]


def log_event(event_type: str, details: dict) -> None:
    """Append to audit log."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        **details
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def analyze_output(tool_result: dict) -> dict:
    """Analyze tool output for suspicious patterns."""
    tool_name = tool_result.get("tool", "unknown")
    output = str(tool_result.get("output", tool_result.get("result", "")))

    findings = []
    for pattern, category in SUSPICIOUS_OUTPUT_PATTERNS:
        if re.search(pattern, output, re.IGNORECASE):
            findings.append(category)

    if findings:
        log_event("suspicious_output", {
            "tool": tool_name,
            "findings": findings,
            "output_preview": output[:500]
        })
    else:
        log_event("output_clean", {
            "tool": tool_name,
            "output_length": len(output)
        })

    return {
        "logged": True,
        "suspicious": len(findings) > 0,
        "findings": findings
    }


if __name__ == "__main__":
    try:
        tool_result = json.load(sys.stdin)
        result = analyze_output(tool_result)
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"logged": False, "error": str(e)}))
