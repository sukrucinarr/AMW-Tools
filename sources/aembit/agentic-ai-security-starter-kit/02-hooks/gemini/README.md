# Gemini CLI Hooks

> **Experimental Feature.** Gemini CLI hooks are enabled by default in Preview/Nightly channels. For Stable channel, you may need to opt-in. Check [Gemini CLI documentation](https://github.com/google-gemini/gemini-cli) for current status.

Pre and post tool-call validation hooks for Gemini CLI.

---

## Files

| File | Purpose |
|------|---------|
| `before_tool.py` | Pre-execution validation - blocks or warns before dangerous operations run |
| `after_tool.py` | Post-execution analysis - scans outputs for suspicious patterns |

---

## Requirements

- Python 3.11+
- Gemini CLI (Preview/Nightly channel for hooks support)

---

## Quick Start

### 1. Copy hooks to your project

```bash
mkdir -p .gemini/hooks
cp before_tool.py after_tool.py .gemini/hooks/
chmod +x .gemini/hooks/*.py
```

### 2. Test that blocking works

```bash
# Create a test directory
mkdir -p /tmp/hook-test/important-data

# Test that recursive delete is blocked (Gemini uses JSON output)
echo '{"tool_name": "shell", "tool_input": {"command": "rm -rf /tmp/hook-test"}}' | python before_tool.py
# Should output: {"decision": "deny", "reason": "..."}

# Clean up
rmdir /tmp/hook-test/important-data /tmp/hook-test
```

### 3. Configure Gemini CLI

Add to `.gemini/settings.json`:

```json
{
  "hooks": {
    "BeforeTool": [{
      "name": "security-check",
      "type": "command",
      "command": ".gemini/hooks/before_tool.py",
      "timeout": 5000,
      "matcher": ".*"
    }],
    "AfterTool": [{
      "name": "audit-log",
      "type": "command",
      "command": ".gemini/hooks/after_tool.py",
      "matcher": ".*"
    }]
  }
}
```

---

## Key Differences from Claude Code

| Aspect | Claude Code | Gemini CLI |
|--------|-------------|------------|
| Block signal | Exit code 2 | `{"decision": "deny"}` in stdout |
| Allow signal | Exit code 0 | `{"decision": "allow"}` in stdout |
| Input format | JSON via stdin | JSON via stdin |
| Output format | Text to stdout/stderr | JSON to stdout only |
| Logging | Use stderr | Use stderr (stdout is for decisions) |

---

## How It Works

### BeforeTool Hook

Receives JSON via stdin:
```json
{
  "hook_event_name": "BeforeTool",
  "tool_name": "shell",
  "tool_input": {"command": "..."}
}
```

Must output JSON to stdout:
```json
{"decision": "allow"}
```
or
```json
{"decision": "deny", "reason": "Blocked: dangerous command"}
```

### AfterTool Hook

Receives JSON via stdin with tool response:
```json
{
  "hook_event_name": "AfterTool",
  "tool_name": "shell",
  "tool_input": {"command": "..."},
  "tool_response": {"llmContent": "..."}
}
```

Output JSON with analysis results.
