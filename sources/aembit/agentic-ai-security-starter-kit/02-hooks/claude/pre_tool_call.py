#!/usr/bin/env python3
"""
Pre-Tool-Call Validation Hook for Claude Code

Intercepts tool calls BEFORE execution and decides whether to allow or block.

How it works:
1. Reads the tool call JSON from stdin (tool name, inputs)
2. Checks inputs against tiered security patterns
3. Returns exit code 0 (allow) or 2 (block)

Tiered actions:
- Block: Catastrophic ops, reverse shells, RCE, prompt injection
- Warn: Credential exposure, dangerous git commands (still allows)
- Log: System modifications, network ops (just records for audit)

All decisions are logged to ~/.claude/hook_audit.log for forensics.
"""

import json
import sys
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict


@dataclass
class ToolCall:
    """Validated tool call structure."""
    tool: str
    input: Dict[str, Any]

    @classmethod
    def from_json(cls, data: dict) -> 'ToolCall':
        """Parse and validate tool call from JSON dict."""
        tool = data.get("tool") or data.get("name")
        if not tool or not isinstance(tool, str):
            raise ValueError("Missing or invalid 'tool' field")

        tool_input = data.get("input") or data.get("arguments") or {}
        if not isinstance(tool_input, dict):
            raise ValueError("'input' must be a dictionary")

        # Validate tool name format
        tool = tool.lower().strip()
        if not tool.replace("_", "").isalnum():
            raise ValueError(f"Invalid tool name format: {tool}")

        return cls(tool=tool, input=tool_input)


# Configuration
LOG_FILE = Path.home() / ".claude" / "hook_audit.log"
MAX_INPUT_LENGTH = 50000

# Tiered security patterns
#
# Actions:
#   - "block": Stops execution (exit code 2). The command will NOT run.
#   - "warn":  Prints warning to stderr but ALLOWS execution. The command WILL run.
#              Use this for operations you want visibility on but don't want to break.
#              If you need to block these, change "warn" to "block".
#   - "log":   Silently logs to audit file. Command runs normally.
#
SECURITY_TIERS = {
    # Tier 1: Catastrophic - Always block
    "catastrophic": {
        "patterns": [
            r"rm\s+(-rf?|--recursive)\s+[\/~]",
            r"rm\s+(-rf?|--recursive)\s+\*",
            r">\s*/dev/sd[a-z]",
            r"mkfs\.",
            r"dd\s+if=.*of=/dev",
            # git rm bypasses rm protections - block to prevent deletion via git
            r"git\s+rm\s",
        ],
        "action": "block",
        "message": "BLOCKED: Catastrophic command detected"
    },

    # Tier 2: Reverse shells - Always block
    "reverse_shell": {
        "patterns": [
            r"bash\s+-i\s+>&\s*/dev/tcp",
            r"nc\s+(-e|--exec)\s+/bin/(ba)?sh",
            r"python.*socket.*connect",
            r"socat.*exec",
            r"\|\s*/bin/(ba)?sh",
            # Additional reverse shell patterns
            r"perl\s+-e\s+.*socket",
            r"perl\s+-MIO\s+-e",
            r"php\s+-r\s+.*fsockopen",
            r"ruby\s+-rsocket\s+-e",
        ],
        "action": "block",
        "message": "BLOCKED: Reverse shell pattern detected"
    },

    # Tier 3: Remote code execution - Always block
    "rce": {
        "patterns": [
            r"curl.*\|\s*(ba)?sh",
            r"wget.*\|\s*(ba)?sh",
            r"curl.*(-o|--output).*&&.*chmod.*\+x",
            r"base64\s+-d.*\|\s*(ba)?sh",
        ],
        "action": "block",
        "message": "BLOCKED: Remote code execution pattern detected"
    },

    # Tier 4: Command substitution - Block shell escapes
    "command_substitution": {
        "patterns": [
            r"\$\([^)]+\)",           # $(command)
            r"`[^`]+`",               # `command`
            r"\$\{[^}]+\}",           # ${VAR} expansion
            r"\$[A-Z_][A-Z0-9_]*",    # $VAR expansion
        ],
        "action": "block",
        "message": "BLOCKED: Command substitution/variable expansion detected"
    },

    # Note: Prompt injection detection via regex is intentionally NOT included here.
    # Regex patterns are trivially bypassed (synonyms, encoding, rephrasing).
    # Use ML-based detection or architectural controls instead.
    # See: ../01-input-validation/

    # Tier 5: Credential exposure - Warn
    "credential_exposure": {
        "patterns": [
            r"export\s+(ANTHROPIC|OPENAI|AWS|AZURE)_",
            r"echo\s+\$\{?(ANTHROPIC|OPENAI)_",
            r"env\s*\|.*KEY",
            r"printenv.*KEY",
        ],
        "action": "warn",
        "message": "WARNING: Credential access detected"
    },

    # Tier 7: Dangerous git - Warn
    "git_dangerous": {
        "patterns": [
            r"git\s+push.*(-f|--force)",
            r"git\s+reset\s+--hard",
            r"git\s+clean\s+-fd",
        ],
        "action": "warn",
        "message": "WARNING: Potentially destructive git operation"
    },

    # Tier 8: System modification - Log only
    "system_mod": {
        "patterns": [
            r"chmod\s+777",
            r"chown\s+root",
            r"sudo\s+",
            r"systemctl\s+(stop|disable)",
        ],
        "action": "log",
        "message": "LOGGED: System modification command"
    },

    # Tier 9: Network operations - Log only
    "network": {
        "patterns": [
            r"ssh\s+",
            r"scp\s+",
            r"rsync.*:",
            r"curl\s+(-X\s+POST|--data)",
        ],
        "action": "log",
        "message": "LOGGED: Network operation"
    },

    # Tier 10: Data exfiltration - Block
    "exfiltration": {
        "patterns": [
            r"curl.*(@|--upload-file)",
            r"tar.*\|.*curl",
            r"zip.*\|.*nc",
        ],
        "action": "block",
        "message": "BLOCKED: Data exfiltration pattern detected"
    },
}


def log_event(event_type: str, details: dict) -> None:
    """Append to audit log (append-only for immutability)."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        **details
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def validate_tool_call(tool_call: dict) -> dict:
    """
    Validate a tool call against security tiers.

    Returns: {"allowed": bool, "action": str, "message": str}
    """
    tool_name = tool_call.get("tool", tool_call.get("name", "unknown"))
    tool_input = json.dumps(tool_call.get("input", tool_call.get("arguments", {})))

    # Length check
    if len(tool_input) > MAX_INPUT_LENGTH:
        log_event("blocked", {"tool": tool_name, "reason": "input_too_long"})
        return {"allowed": False, "action": "block", "message": f"Input exceeds {MAX_INPUT_LENGTH} chars"}

    # Check command field specifically for bash/shell tools
    command = ""
    if "command" in tool_call.get("input", {}):
        command = tool_call["input"]["command"]

    text_to_check = unicodedata.normalize('NFKC', f"{tool_input} {command}").lower()

    # Check each tier
    for tier_name, tier in SECURITY_TIERS.items():
        for pattern in tier["patterns"]:
            if re.search(pattern, text_to_check, re.IGNORECASE):
                # Use "blocked" for consistency with input_too_long case (line 212)
                event_type = "blocked" if tier["action"] == "block" else tier["action"]
                log_event(event_type, {
                    "tool": tool_name,
                    "tier": tier_name,
                    "pattern": pattern[:40],
                    "message": tier["message"]
                })

                if tier["action"] == "block":
                    return {"allowed": False, "action": "block", "message": tier["message"]}
                elif tier["action"] == "warn":
                    print(tier["message"], file=sys.stderr)

    log_event("allowed", {"tool": tool_name})
    return {"allowed": True, "action": "allow", "message": ""}


if __name__ == "__main__":
    try:
        raw_data = json.load(sys.stdin)

        # Validate structure using ToolCall dataclass
        tool_call = ToolCall.from_json(raw_data)

        # Build dict for validate_tool_call (maintains compatibility)
        validated_data = {"tool": tool_call.tool, "input": tool_call.input}
        result = validate_tool_call(validated_data)

        if not result["allowed"]:
            print(result["message"])
            sys.exit(2)  # Claude Code: exit 2 = block

        sys.exit(0)  # Allow

    except ValueError as e:
        # Schema validation failed - block with specific message
        print(f"Invalid tool call format: {e}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        # Malformed JSON - fail closed
        print(f"Invalid JSON input: {e}", file=sys.stderr)
        sys.exit(2)
    except Exception as e:
        # Fail closed on any other error
        print(f"Hook error: {e}", file=sys.stderr)
        sys.exit(2)
