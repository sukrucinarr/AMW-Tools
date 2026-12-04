#!/usr/bin/env python3
"""
Append-Only Audit Logger for Agentic AI

Creates immutable JSONL logs of all agent actions.

Each day gets its own log file (YYYY-MM-DD_audit.jsonl).
Files are append-only - never modified, only added to.

Use this to:
- Log all tool calls with their inputs/outputs
- Record security decisions (allowed/blocked/warned)
- Track credential issuance and revocation
- Build an audit trail for forensic analysis
"""

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional
import os


class AuditEventType(str, Enum):
    """Valid event types for audit logging."""
    TOOL_CALL = "tool_call"
    CREDENTIAL_ISSUE = "credential_issue"
    CREDENTIAL_REVOKE = "credential_revoke"
    CREDENTIAL_ROTATE = "credential_rotate"
    SECURITY_BLOCK = "security_block"
    SECURITY_WARN = "security_warn"

class AuditLogger:
    """Append-only JSONL audit logger."""

    # Patterns for sensitive data that should be redacted
    # Note: Order matters - more specific patterns should come before general ones
    SENSITIVE_PATTERNS = [
        # Password patterns - capture quoted values, key=value pairs, and unquoted values
        # Uses greedy match to end of line or next delimiter to avoid partial leaks
        (r'(password|passwd|pwd)\s*[:=]\s*["\']?[^"\'\s,;}\]]+["\']?', '[REDACTED_PASSWORD]'),
        # JDBC connection strings with embedded passwords (jdbc:mysql://user:pass@host)
        (r'jdbc:[a-z]+://[^:]+:[^@\s]+@', 'jdbc:[REDACTED_JDBC_CREDS]@'),
        # API keys in query strings (?api_key=xxx or &api_key=xxx)
        (r'[?&](api[_-]?key|apikey|key)=[^&\s]+', '?api_key=[REDACTED_API_KEY]'),
        (r'(api[_-]?key|apikey)\s*[:=]\s*["\']?[^"\'\s,;}\]]+["\']?', '[REDACTED_API_KEY]'),
        (r'(secret|token)\s*[:=]\s*["\']?[^"\'\s,;}\]]+["\']?', '[REDACTED_SECRET]'),
        # Auth headers - Bearer, Basic, and standalone JWT tokens
        (r'(Bearer|Basic)\s+[A-Za-z0-9+/=._-]+', '[REDACTED_AUTH]'),
        # Standalone JWT tokens (header.payload.signature format)
        (r'eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[REDACTED_JWT]'),
        # AWS credentials
        (r'AKIA[0-9A-Z]{16}', '[REDACTED_AWS_KEY_ID]'),
        (r'aws_secret_access_key\s*[:=]\s*["\']?[^"\'\s,;}\]]+["\']?', '[REDACTED_AWS_SECRET]'),
        # Azure service principal secrets (typically 34-40 char base64-like strings)
        (r'(client_secret|clientSecret|azure_client_secret)\s*[:=]\s*["\']?[A-Za-z0-9~._-]{34,}["\']?', '[REDACTED_AZURE_SECRET]'),
        # Google Cloud service account keys (private_key field in JSON)
        (r'"private_key"\s*:\s*"-----BEGIN [^"]+-----"', '"private_key": "[REDACTED_GCP_KEY]"'),
        # Google Cloud service account key IDs
        (r'"private_key_id"\s*:\s*"[a-f0-9]{40}"', '"private_key_id": "[REDACTED_GCP_KEY_ID]"'),
        # GitHub tokens
        (r'ghp_[a-zA-Z0-9]{36}', '[REDACTED_GITHUB_PAT]'),
        (r'gho_[a-zA-Z0-9]{36}', '[REDACTED_GITHUB_OAUTH]'),
        (r'github_pat_[a-zA-Z0-9_]{22,}', '[REDACTED_GITHUB_PAT]'),
        # Slack tokens
        (r'xox[baprs]-[a-zA-Z0-9-]+', '[REDACTED_SLACK_TOKEN]'),
        # Private keys (PEM format)
        (r'-----BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----', '[REDACTED_PRIVATE_KEY]'),
        # Connection strings (generic URI format)
        (r'(mongodb|postgres|mysql|redis)://[^\s]+', '[REDACTED_CONNECTION_STRING]'),
    ]

    def __init__(self, log_dir: str = None, redact_sensitive: bool = True) -> None:
        self.log_dir = Path(log_dir or os.environ.get("AUDIT_LOG_DIR", "./audit_logs"))
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.redact_sensitive = redact_sensitive

    def _redact_sensitive(self, text: str) -> str:
        """Redact sensitive patterns from text to prevent credential leaks in logs."""
        if not self.redact_sensitive or not text:
            return text
        import re
        for pattern, replacement in self.SENSITIVE_PATTERNS:
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        return text

    def _get_log_file(self) -> Path:
        """Get today's log file path."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return self.log_dir / f"{today}_audit.jsonl"

    def log(
        self,
        event_type: AuditEventType,
        agent_id: str,
        session_id: str,
        tool_name: Optional[str] = None,
        tool_input: Optional[dict] = None,
        tool_output: Optional[str] = None,
        security_decision: Optional[str] = None,
        security_reason: Optional[str] = None,
        **extra
    ) -> None:
        """
        Log an agent action (append-only).

        Args:
            event_type: 'tool_call', 'credential_issue', 'credential_revoke', etc.
            agent_id: Identifier for the agent
            session_id: Session identifier
            tool_name: Name of tool being called
            tool_input: Tool input parameters (truncated)
            tool_output: Tool output (truncated)
            security_decision: 'allowed', 'blocked', 'warned'
            security_reason: Reason for security decision
            **extra: Additional fields to log
        """
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type.value,
            "agent_id": agent_id,
            "session_id": session_id,
            "tool_name": tool_name,
            "tool_input": self._redact_sensitive(self._truncate(json.dumps(tool_input))) if tool_input else None,
            "tool_output": self._redact_sensitive(self._truncate(tool_output)) if tool_output else None,
            "security_decision": security_decision,
            "security_reason": security_reason,
            **extra
        }

        # Append-only write
        log_file = self._get_log_file()
        with open(log_file, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def _truncate(self, text: str, max_len: int = 1000) -> str:
        """Truncate long strings."""
        if len(text) > max_len:
            return text[:max_len] + "...[truncated]"
        return text

    def log_tool_call(
        self,
        agent_id: str,
        session_id: str,
        tool_name: str,
        tool_input: dict,
        decision: str = "allowed",
        reason: str = ""
    ) -> None:
        """Convenience method for logging tool calls."""
        self.log(
            event_type=AuditEventType.TOOL_CALL,
            agent_id=agent_id,
            session_id=session_id,
            tool_name=tool_name,
            tool_input=tool_input,
            security_decision=decision,
            security_reason=reason
        )

    def log_credential_event(
        self,
        agent_id: str,
        session_id: str,
        action: str,  # 'issue', 'revoke', 'rotate'
        credential_type: str,
        credential_id: str,
        **extra
    ) -> None:
        """Log credential lifecycle events."""
        # Map action string to enum
        action_map = {
            "issue": AuditEventType.CREDENTIAL_ISSUE,
            "revoke": AuditEventType.CREDENTIAL_REVOKE,
            "rotate": AuditEventType.CREDENTIAL_ROTATE,
        }
        event_type = action_map.get(action)
        if event_type is None:
            raise ValueError(f"Invalid credential action: {action}. Must be one of: {list(action_map.keys())}")
        self.log(
            event_type=event_type,
            agent_id=agent_id,
            session_id=session_id,
            credential_type=credential_type,
            credential_id=credential_id,
            **extra
        )


# Global logger instance
_logger = None

def get_logger(log_dir: str = None) -> AuditLogger:
    """Get or create global audit logger."""
    global _logger
    if _logger is None:
        _logger = AuditLogger(log_dir)
    return _logger


if __name__ == "__main__":
    # Demo
    logger = get_logger()

    logger.log_tool_call(
        agent_id="agent-001",
        session_id="session-abc",
        tool_name="bash",
        tool_input={"command": "ls -la"},
        decision="allowed"
    )

    logger.log_tool_call(
        agent_id="agent-001",
        session_id="session-abc",
        tool_name="bash",
        tool_input={"command": "rm -rf /"},
        decision="blocked",
        reason="Catastrophic command detected"
    )

    print(f"Logs written to: {logger._get_log_file()}")
