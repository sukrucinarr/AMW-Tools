# Policy Engine

Declarative policies to control what AI agents can do, using Open Policy Agent.

**Threats addressed:** Privilege Escalation, Unauthorized Access, Tool Misuse

> **Starting point, not production-ready.** Production deployments would add policy versioning, testing pipelines, and integration with your identity provider.

---

## What This Helps Prevent

AI agents execute actions on your behalf. Without policy controls, there's less protection against:

- **Unintended data deletion** - An agent running `rm -rf /production/database/`
- **Credential exposure** - Accessing `.env` files, secrets managers, API keys
- **Privilege escalation** - Using `sudo`, modifying permissions, executing arbitrary code
- **Data exfiltration** - Sending sensitive files to external endpoints

**Example scenario:** An attacker uses prompt injection to convince your agent to "clean up temporary files" or "help debug by reading the environment." The agent has tool access, so it complies. Policy controls add a layer that checks whether the agent's role should be allowed to perform that action on that resource.

Hooks (see [02-hooks](../02-hooks/)) can block specific dangerous commands (like `rm -rf /`), but policy engines answer a different question: **"Is this agent authorized to perform this type of action on this resource?"**

---

## How It Connects to Hooks

```
┌─────────────────────────────────────────────────────────────────────┐
│                        TOOL CALL FLOW                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│   User Input ──► Agent ──► Tool Call Request                        │
│                               │                                     │
│                               ▼                                     │
│                    ┌──────────────────┐                             │
│                    │   Pre-Hook       │ ◄── Pattern-based blocking  │
│                    │   (02-hooks)     │     ("rm -rf" → BLOCK)      │
│                    └────────┬─────────┘                             │
│                             │                                       │
│                             ▼                                       │
│                    ┌──────────────────┐                             │
│                    │  Policy Engine   │ ◄── Role-based decisions    │
│                    │  (this module)   │     ("Can reader delete?")  │
│                    └────────┬─────────┘                             │
│                             │                                       │
│               ┌─────────────┼─────────────┐                         │
│               ▼             ▼             ▼                         │
│           ALLOWED      NEED APPROVAL    DENIED                      │
│               │             │             │                         │
│               ▼             ▼             ▼                         │
│           Execute      Pause for       Block &                      │
│            Tool         Human          Log                          │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

**Hooks vs. Policy Engine:**
- **Hooks** match patterns: "block any command containing `rm -rf /`"
- **Policy Engine** checks authorization: "does this agent's role allow file deletion?"

Use both. Hooks catch obvious dangerous patterns. Policy catches role violations.

---

## Files

| File | Purpose |
|------|---------|
| `agent_policies.rego` | OPA policy definitions for role-based access control |
| `test_policies.sh` | Policy test runner for validating rules |
| `test_policy_integration.py` | Python integration tests |

---

## Requirements

- [OPA CLI](https://www.openpolicyagent.org/docs/latest/#running-opa) (Open Policy Agent)
- Python 3.11+ (for integration tests)

---

## Quick Start

```bash
# Install OPA (Linux)
curl -L -o opa https://openpolicyagent.org/downloads/v0.70.0/opa_linux_amd64_static
chmod +x opa && sudo mv opa /usr/local/bin/

# Run policy tests
chmod +x test_policies.sh
./test_policies.sh
```

---

## What It Does

Instead of hardcoding security rules in Python, you write them declaratively in Rego (OPA's policy language). This makes policies:

- **Auditable** - Security team can review policies without reading code
- **Testable** - Run policy tests independently of your agent code
- **Composable** - Combine multiple policies without conflicts

### How Policy Evaluation Works

1. Agent requests an action (e.g., "write_file to /etc/passwd")
2. Your code queries OPA with the agent's role, requested action, and approval status
3. OPA returns a decision with `allowed`, `denied`, `requires_approval`, and `has_approval` flags

### Role Permissions

| Role | Allowed Tools |
|------|---------------|
| `reader` | read_file, search, list_files, grep |
| `writer` | + write_file, edit_file |
| `admin` | + delete_file, execute, bash |

> **Note:** These are generic tool names used by the policy. The integration code maps platform-specific tool names (e.g., Claude Code's `Read`, `Write`, `Bash`) to these generic categories. See the `infer_action()` function in the integration example.

**Why these roles?** The tiers mirror common privilege patterns:

- **Reader** - Code review, documentation lookup, codebase exploration. No writes means no damage from injection attacks.
- **Writer** - Active development. Can modify code but can't delete or execute arbitrary commands.
- **Admin** - Deployment, cleanup, system administration. Full access, but every action should be logged and auditable.

**Why these specific tools?** The mapping reflects real Claude Code tools:
- `read_file`, `list_files`, `grep` - Non-destructive read operations
- `write_file`, `edit_file` - Code modification (writer needs these)
- `delete_file` - Destructive, requires admin
- `execute`, `bash` - Arbitrary code execution, highest risk

Adapt these roles to your organization. A "deployer" role might have `deploy` and `rollback` but not `delete_file`. A "reviewer" might be read-only but with access to `git` commands.

### Automatic Approval Requirements

Approval required for:
- **High-risk actions:** `delete`, `execute`, `deploy`, `modify_permissions`, `bash`
- **Sensitive resources:** paths containing `production`, `credentials`, `pii`, `secrets`, `admin`, `.env`

The policy returns four flags: `allowed`, `denied`, `requires_approval`, and `has_approval`. Your integration code should check them in order:

1. If `denied` → Block (explicit policy violation)
2. If `requires_approval` and not `has_approval` → Pause for human approval
3. Otherwise → Allow

High-risk actions (delete, execute, bash) and sensitive resources (production, credentials, etc.) always require approval, even for admins.

---

## Configuration

Add new roles in `agent_policies.rego`:

```rego
role_tools := {
    "reader": ["read_file", "search"],
    "deployer": ["read_file", "deploy", "rollback"],  # New role
    "admin": ["read_file", "search", "list_files", "grep", "write_file", "edit_file", "delete_file", "execute", "bash"]
}
```

Add sensitive patterns:

```rego
sensitive_patterns := ["production", "credentials", "pii", "secrets", "admin", ".env"]
```

---

## Integration

The policy engine integrates with hooks. Your pre-hook calls OPA before allowing tool execution.

> **Note:** This example is for Claude Code. Other platforms (LangChain, OpenAI Agents SDK, Gemini) would call OPA from their respective middleware or callback systems. The OPA query is the same; only the hook/callback integration differs.

**Where does this code run?** In your pre-hook script (e.g., `pre_tool_call.py` from [02-hooks/claude](../02-hooks/claude/)). The flow:

1. Claude Code triggers `PreToolUse` hook
2. Hook receives tool call JSON on stdin
3. Hook calls OPA to check policy
4. Based on OPA's decision: block (exit 2), allow (exit 0), or pause for approval

```python
# In your pre_tool_call.py hook
import subprocess
import json
import sys
import os

# Path to policy file - adjust for your setup
POLICY_PATH = os.path.expanduser("~/.claude/policies/agent_policies.rego")

def check_policy(tool_call: dict) -> dict:
    """Query OPA for authorization decision."""
    input_json = json.dumps({
        "agent_role": os.environ.get("AGENT_ROLE", "reader"),  # Set per-session
        "action": infer_action(tool_call),
        "tool": tool_call.get("tool"),
        "resource": tool_call.get("input", {}).get("path", ""),
        "has_approval": False  # Human approval workflow not shown here
    })

    result = subprocess.run(
        ["opa", "eval", "-d", POLICY_PATH, "-I", "data.agent.policy.decision"],
        input=input_json,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        return {"denied": True, "reason": "Policy evaluation failed"}

    # Parse OPA output (returns nested structure)
    output = json.loads(result.stdout)
    return output.get("result", [{}])[0].get("expressions", [{}])[0].get("value", {})


def infer_action(tool_call: dict) -> str:
    """Map tool names to action categories."""
    tool = tool_call.get("tool", "").lower()
    if tool in ["read", "read_file", "grep", "search", "list_files"]:
        return "read"
    if tool in ["write", "write_file", "edit", "edit_file"]:
        return "write"
    if tool in ["delete", "delete_file", "rm"]:
        return "delete"
    if tool in ["bash", "execute"]:
        return "execute"
    return "unknown"


# Main hook logic
if __name__ == "__main__":
    tool_call = json.load(sys.stdin)
    decision = check_policy(tool_call)

    if decision.get("denied"):
        print(f"POLICY DENIED: {decision.get('reason')}", file=sys.stderr)
        sys.exit(2)  # Block execution

    if decision.get("requires_approval") and not decision.get("has_approval"):
        print(f"APPROVAL REQUIRED: {decision.get('reason')}", file=sys.stderr)
        # In production: trigger approval workflow, then re-run with has_approval=True
        sys.exit(2)  # Block until approval granted

    sys.exit(0)  # Allow execution
```

**Setting the agent role:** The `AGENT_ROLE` environment variable determines authorization level. Set it when launching Claude Code:

```bash
# For code review sessions
AGENT_ROLE=reader claude

# For development work
AGENT_ROLE=writer claude

# For deployment/admin tasks (use sparingly)
AGENT_ROLE=admin claude
```

---

## Testing Your Integration

After setting up the hook integration, verify it works:

```bash
# Test 1: Reader role can read files
echo '{"tool": "read_file", "input": {"path": "/docs/readme.md"}}' | \
  AGENT_ROLE=reader python your_hook.py
echo $?  # Should be 0 (allowed)

# Test 2: Reader role cannot delete files
echo '{"tool": "delete_file", "input": {"path": "/docs/readme.md"}}' | \
  AGENT_ROLE=reader python your_hook.py
echo $?  # Should be 2 (blocked)

# Test 3: Any role accessing sensitive paths requires approval
echo '{"tool": "read_file", "input": {"path": "/config/credentials.json"}}' | \
  AGENT_ROLE=admin python your_hook.py
echo $?  # Should be 2 (requires approval)
```

Run the built-in policy tests to verify the Rego rules themselves:

```bash
./test_policies.sh
```

---

## Related

- [Hooks](../02-hooks/) - Enforce policy decisions at tool call boundaries
