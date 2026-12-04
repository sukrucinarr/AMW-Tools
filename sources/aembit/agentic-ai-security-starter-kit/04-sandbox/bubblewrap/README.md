# Bubblewrap Sandbox

Unprivileged namespace-based sandboxing with explicit configuration.

**Platform:** Linux only (uses kernel namespaces)

**Best for:** Linux deployments requiring low-latency command wrapping, AI agent tool sandboxing, CI environments.

> **Note:** Bubblewrap doesn't work on macOS or Windows. For cross-platform needs, use [Docker](../docker/).

---

## Files

| File | Purpose |
|------|---------|
| `sandbox.sh` | Wrapper script for sandboxed execution |
| `test_isolation.sh` | Verify network isolation is working |
| `hook_example.py` | Example PreToolUse hook for AI agents |

---

## Quick Start

```bash
# Install
sudo apt install bubblewrap

# Run with full isolation
bwrap --unshare-all --die-with-parent \
    --ro-bind /usr /usr --symlink usr/bin /bin \
    --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --proc /proc --dev /dev --tmpfs /tmp \
    -- /bin/echo "Hello from sandbox"

# Use wrapper script
./sandbox.sh "curl https://example.com"  # Should fail - no network
./sandbox.sh "echo hello"                 # Works
```

---

## Key Flags

| Flag | Purpose |
|------|---------|
| `--unshare-all` | Isolate ALL namespaces (PID, net, mount, IPC, UTS) |
| `--unshare-net` | Network isolation only |
| `--die-with-parent` | Kill sandbox when parent process dies |
| `--cap-drop ALL` | Remove all capabilities |
| `--ro-bind SRC DST` | Read-only bind mount |
| `--bind SRC DST` | Read-write bind mount |
| `--tmpfs PATH` | Empty tmpfs at path |
| `--symlink SRC DST` | Create symlink (for modern Linux /bin → /usr/bin) |
| `--proc /proc` | Mount /proc (required for many commands) |
| `--dev /dev` | Mount minimal /dev |
| `--chdir PATH` | Set working directory inside sandbox |

---

## Modern Linux Compatibility

On modern Linux distributions, `/bin`, `/lib`, `/lib64` are symlinks to `/usr/*`:

```bash
# Wrong - fails on modern Linux
--ro-bind /bin /bin    # Error: /bin is a symlink

# Correct - use symlinks
--ro-bind /usr /usr
--symlink usr/bin /bin
--symlink usr/lib /lib
--symlink usr/lib64 /lib64
```

---

## Security Controls

Bubblewrap is minimal - you explicitly enable each feature:

| Feature | How to Enable |
|---------|---------------|
| Network isolation | `--unshare-net` or `--unshare-all` |
| PID isolation | `--unshare-pid` or `--unshare-all` |
| Filesystem isolation | `--ro-bind`, `--tmpfs` |
| Capability dropping | `--cap-drop ALL` |
| Die with parent | `--die-with-parent` |

**Note:** Bubblewrap does NOT have built-in:
- Resource limits (use cgroups separately)
- Seccomp syscall filtering (add with `--seccomp`)
- Pre-built profiles (you define everything)

---

## AI Agent Integration

Bubblewrap is ideal for wrapping AI agent tool calls because:
1. **Low latency** (10-50ms) doesn't slow down tool execution
2. **Unprivileged** - no SUID binary or daemon required
3. **Hook integration** - wrap commands via PreToolUse hooks

### Claude Code Hook Example

```python
#!/usr/bin/env python3
# hook_example.py - PreToolUse hook that wraps Bash commands with bwrap

import json
import sys
import shlex
import os

def wrap_with_bubblewrap(command: str, cwd: str) -> str:
    """Wrap command with bubblewrap for network isolation."""
    args = [
        'bwrap',
        '--unshare-all',
        '--die-with-parent',
        '--cap-drop', 'ALL',
        '--ro-bind', '/usr', '/usr',
        '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib',
        '--symlink', 'usr/lib64', '/lib64',
        '--ro-bind-try', '/etc/resolv.conf', '/etc/resolv.conf',
        '--ro-bind-try', '/etc/hosts', '/etc/hosts',
        '--proc', '/proc',
        '--dev', '/dev',
        '--tmpfs', '/tmp',
        '--ro-bind', cwd, '/workspace',
        '--chdir', '/workspace',
        '--', '/bin/sh', '-c', command
    ]
    return ' '.join(shlex.quote(arg) for arg in args)

def main():
    # Read hook input from stdin
    hook_data = json.load(sys.stdin)
    tool_name = hook_data.get('tool_name')
    tool_input = hook_data.get('tool_input', {})

    # Only wrap Bash commands when sandbox marker exists
    sandbox_marker = os.path.expanduser('~/.sandbox-active')
    if tool_name == 'Bash' and os.path.exists(sandbox_marker):
        command = tool_input.get('command', '')
        if command:
            wrapped = wrap_with_bubblewrap(command, os.getcwd())
            # Return updatedInput with ALL original fields (Claude Code requirement)
            response = {
                'hookSpecificOutput': {
                    'hookEventName': 'PreToolUse',
                    'permissionDecision': 'allow',
                    'updatedInput': {**tool_input, 'command': wrapped}
                }
            }
            print(json.dumps(response))
            sys.exit(0)

    # Allow other tools through unchanged
    sys.exit(0)

if __name__ == '__main__':
    main()
```

**Important:** When returning `updatedInput`, you MUST include ALL original `tool_input` fields, not just the modified `command`. Claude Code ignores partial updates.

---

## Python Integration

```python
import subprocess
import shlex

def run_in_bubblewrap(command: str, cwd: str = None, timeout: int = 30) -> tuple[str, str, int]:
    """Run command in Bubblewrap sandbox with network isolation."""
    cwd = cwd or os.getcwd()

    bwrap_cmd = [
        'bwrap',
        '--unshare-all',
        '--die-with-parent',
        '--cap-drop', 'ALL',
        '--ro-bind', '/usr', '/usr',
        '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib',
        '--symlink', 'usr/lib64', '/lib64',
        '--proc', '/proc',
        '--dev', '/dev',
        '--tmpfs', '/tmp',
        '--ro-bind', cwd, '/workspace',
        '--chdir', '/workspace',
        '--', '/bin/sh', '-c', command
    ]

    result = subprocess.run(
        bwrap_cmd,
        capture_output=True,
        text=True,
        timeout=timeout
    )
    return result.stdout, result.stderr, result.returncode
```

---

## Testing

```bash
# Test network isolation
./test_isolation.sh

# Manual tests
./sandbox.sh "curl https://example.com"  # Should fail
./sandbox.sh "wget https://example.com"  # Should fail
./sandbox.sh "echo hello"                 # Should work
./sandbox.sh "ls /workspace"              # Should show CWD contents
```

---

## Known Limitations

| Limitation | Workaround |
|------------|------------|
| No resource limits | Use cgroups v2 separately |
| No seccomp by default | Add `--seccomp` with rules file |
| Manual configuration | Create wrapper scripts |
| No profiles | Define your own standard configs |

---

## Trade-offs

| Advantage | Disadvantage |
|-----------|--------------|
| 10-50ms latency | Linux only |
| Unprivileged operation | Manual configuration required |
| Explicit/auditable | No pre-built profiles |
| No SUID binary | No built-in resource limits |

For simpler setup with profiles, see [../firejail/](../firejail/).
For cross-platform support, see [../docker/](../docker/).
