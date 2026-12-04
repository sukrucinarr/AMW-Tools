# Claude Code Hooks

Pre and post tool-call validation hooks for [Claude Code](https://docs.anthropic.com/en/docs/claude-code).

---

## Files

| File | Purpose |
|------|---------|
| `pre_tool_call.py` | Pre-execution validation - blocks or warns before dangerous operations run |
| `post_tool_audit.py` | Post-execution analysis - scans outputs for injection attempts or credential leaks |
| `test_hook_patterns.py` | Test suite for validating hook pattern matching |

---

## Requirements

- Python 3.11+
- Claude Code installed

---

## Quick Start

### 1. Copy hooks to Claude Code config

```bash
mkdir -p ~/.claude/hooks
cp pre_tool_call.py post_tool_audit.py ~/.claude/hooks/
chmod +x ~/.claude/hooks/*.py
```

### 2. Test that blocking works

```bash
# Create a test directory
mkdir -p /tmp/hook-test/important-data

# Test that recursive delete is blocked
echo '{"tool": "bash", "input": {"command": "rm -rf /tmp/hook-test"}}' | python pre_tool_call.py
echo $?  # Should be 2 (blocked)

# Clean up
rmdir /tmp/hook-test/important-data /tmp/hook-test
```

### 3. Configure Claude Code

Add to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{ "type": "command", "command": "python ~/.claude/hooks/pre_tool_call.py", "timeout": 5000 }]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{ "type": "command", "command": "python ~/.claude/hooks/post_tool_audit.py" }]
      }
    ]
  }
}
```

---

## How It Works

### Pre-Tool-Call Validation

The `pre_tool_call.py` hook runs BEFORE Claude executes a tool. It can **block** the operation (exit code 2) or **allow** it (exit code 0).

Exit codes:
- `0` - Allow execution
- `2` - Block execution

### Post-Tool-Call Analysis

The `post_tool_audit.py` hook runs AFTER the tool executes. It analyzes output for suspicious patterns and logs findings.

**Important:** By the time this hook runs, the agent has already seen the output. This is for detection and alerting, not prevention.

---

## Configuration

Add custom patterns to `SECURITY_TIERS` in `pre_tool_call.py`:

```python
SECURITY_TIERS["my_custom_tier"] = {
    "patterns": [r"my_pattern"],
    "action": "block",  # or "warn" or "log"
    "message": "BLOCKED: Custom pattern detected"
}
```

All tool calls log to `~/.claude/hook_audit.log` (append-only).

---

## Known Trade-offs

The hook blocks all shell variable expansion (`$VAR`, `${VAR}`, `$(cmd)`) to prevent command injection. This means legitimate commands like `echo $HOME` will be blocked. If you need environment variable access, use Python's `os.environ.get()` or allowlist specific variables in the `command_substitution` tier.
