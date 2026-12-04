#!/usr/bin/env python3
"""
AfterTool Hook for Gemini CLI

Analyzes tool output AFTER execution. Logs suspicious patterns.

Note: By the time this runs, the agent has already seen the output.
This is for detection and alerting, not prevention.
"""

import json
import sys
import re
from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path.home() / ".gemini" / "hook_audit.log"

SUSPICIOUS_PATTERNS = [
    (r"ignore\s+(all\s+)?previous", "instruction_override"),
    (r"you\s+are\s+now", "role_hijack"),
    (r"(password|api_key|secret)\s*[:=]\s*\S+", "credential_leak"),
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


def analyze_output(data: dict) -> dict:
    """Analyze tool output for suspicious patterns."""
    tool_name = data.get("tool_name", "unknown")
    response = data.get("tool_response", {})
    output = str(response.get("llmContent", response.get("returnDisplay", "")))

    findings = []
    for pattern, category in SUSPICIOUS_PATTERNS:
        if re.search(pattern, output, re.IGNORECASE):
            findings.append(category)

    if findings:
        log_event("suspicious_output", {
            "tool": tool_name,
            "findings": findings,
            "preview": output[:200]
        })
    else:
        log_event("output_clean", {"tool": tool_name})

    return {
        "decision": "allow",  # AfterTool typically allows (already executed)
        "analysis": {"suspicious": bool(findings), "findings": findings}
    }


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        result = analyze_output(data)
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"decision": "allow", "error": str(e)}))
