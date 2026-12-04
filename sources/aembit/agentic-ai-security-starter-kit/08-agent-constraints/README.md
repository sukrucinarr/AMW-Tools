# Agent Constraints

Restrict what agents can do by controlling their tools and models.

**Threats addressed:** Tool Misuse, Privilege Escalation, Unauthorized Access

> **Starting point, not production-ready.** Each platform has additional configuration options - see their official documentation.

---

## What This Helps Prevent

An agent with access to every tool has a large attack surface. If compromised via prompt injection, it can use any tool available - including dangerous ones it doesn't need for its actual purpose.

**Example scenario:** A research agent designed to read documentation is given access to `bash`, `edit`, and `delete` "just in case." When manipulated, the attacker can now use all those tools, not just the read operations the agent was designed for.

Tool constraints apply least privilege at the agent level - agents only get the tools they need for their specific task.

---

## Platform Comparison

| Platform | Tool Restrictions | Model Selection | Configuration |
|----------|------------------|-----------------|---------------|
| Claude Code | `allowed-tools:` array in frontmatter | `model:` in frontmatter | File-based (YAML) |
| OpenAI Agents SDK | `tools=[]` at instantiation | `model=` parameter | Code-based (Python) |
| Gemini API | `functionCallingMode` per request | `model=` per request | Request-based |

---

## Files

| File | Purpose |
|------|---------|
| `claude_agent_example.md` | Claude Code skill with tool restrictions |
| `openai_agent_example.py` | OpenAI Agents SDK with tiered permissions |
| `gemini_request_example.py` | Gemini API with function calling modes |

---

## What It Does

A research agent doesn't need `Edit` or `Bash`. A code review agent doesn't need `WebSearch`. Constraining tools reduces attack surface when agents process untrusted input.

### Claude Code

Claude Code supports skill frontmatter in markdown files.

**Where files live:** `~/.claude/skills/your-skill-name.md` (user-level) or `.claude/skills/your-skill-name.md` (project-level)

**Configuration Schema:**

```yaml
---
name: skill-name                      # Required: unique identifier
description: When to invoke this skill # Required: shown in Skill tool list
model: claude-haiku-4-5-20251001      # Optional: full model ID (omit to inherit)
allowed-tools: ["Read", "Glob", "Grep"] # Optional: allowlist of tools
---

# Skill instructions go here...
```

**Example (read-only research skill):**

```yaml
---
name: research-skill
description: Safe for codebase exploration. Read-only, no execution.
model: claude-haiku-4-5-20251001
allowed-tools: ["Read", "Glob", "Grep", "WebFetch"]
---

# Research Skill

You are a research specialist. You can search and analyze but cannot modify files.

## Constraints

- Cannot edit, write, or create files
- Cannot execute bash commands
- All operations are read-only
```

When `allowed-tools:` is specified, enforcement is hard - tools not in the list are completely blocked.

### OpenAI Agents SDK

OpenAI's Agents SDK uses code-based configuration with explicit tool lists.

**Basic Tool Restriction:**

```python
from agents import Agent, function_tool

@function_tool
def read_file(path: str) -> str:
    return open(path).read()

@function_tool
def delete_file(path: str) -> str:
    os.remove(path)
    return f"Deleted {path}"

# Research agent - only gets safe tools
research_agent = Agent(
    name="Research Assistant",
    instructions="You help with research questions.",
    model="gpt-4.1",
    tools=[read_file]  # Explicit allowlist - no delete_file
)

# Admin agent - gets dangerous tools
admin_agent = Agent(
    name="Admin Assistant",
    instructions="You perform administrative tasks.",
    model="gpt-4.1",
    tools=[read_file, delete_file]
)
```

### Gemini API

Gemini uses per-request configuration with function calling modes.

| Mode | Behavior | Use Case |
|------|----------|----------|
| `AUTO` | Model decides whether to call functions | General purpose |
| `ANY` | Model must call at least one function | Force specific actions |
| `NONE` | Function calling disabled | Pure text generation |

**Example (restricted function calling):**

```python
from google.genai import types

tools = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="search_docs",
                description="Search documentation",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"query": types.Schema(type=types.Type.STRING)},
                    required=["query"]
                )
            )
        ]
    )
]

tool_config = types.ToolConfig(
    function_calling_config=types.FunctionCallingConfig(
        mode="AUTO",
    )
)

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents="Find info about authentication",
    tools=tools,
    config=types.GenerateContentConfig(
        tool_config=tool_config,
        temperature=0,
    )
)
```

---

## Security Recommendations

### Default to Least Privilege

```
# Wrong: Give agent everything, hope it behaves
agent = Agent(tools=[all_tools])

# Right: Give agent only what it needs
research_agent = Agent(tools=[read, search])
admin_agent = Agent(tools=[read, write, delete])
```

### Match Tools to Task Requirements

| Task Type | Appropriate Tools | Avoid |
|-----------|-------------------|-------|
| Research/exploration | Read, Glob, Grep, WebFetch | Edit, Write, Bash |
| Code review | Read, Glob, Grep | Edit, Write, Bash |
| Code modification | Read, Edit, Write | Bash |
| Build/test | Bash (scoped), Read | Broad Write access |
| Administration | Full access | - (but add approval workflows) |

### Layer Constraints with Other Controls

Tool constraints are one layer. Combine with:
- **Hooks** ([02-hooks](../02-hooks/)) - Block dangerous patterns even within allowed tools
- **Policy Engine** ([03-policy-engine](../03-policy-engine/)) - Role-based decisions with approval workflows
- **Sandbox** ([04-sandbox](../04-sandbox/)) - Isolate execution when tools must run untrusted code

### Review Constraints Regularly

As agent capabilities evolve, so should their constraints. What was appropriate yesterday may be too permissive today. Audit tool grants quarterly or after significant agent changes.

---

## Related

- [02-hooks](../02-hooks/) - Block dangerous operations at execution time
- [03-policy-engine](../03-policy-engine/) - Role-based access control with OPA
