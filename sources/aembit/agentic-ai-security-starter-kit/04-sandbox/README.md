# Sandbox

Isolation techniques for executing untrusted agent code safely.

**Threats addressed:** Code Execution, Resource Exhaustion, Data Exfiltration

> **Starting points, not production-ready.** For stronger guarantees, look at gVisor, Firecracker, or hosted solutions like [E2B](https://e2b.dev) or [Modal](https://modal.com).

---

## What This Helps Prevent

When an agent executes code, that code runs with whatever permissions the agent has. Without isolation, malicious or buggy code can access the filesystem, network, and system resources.

**Example scenario:** An agent runs user-provided Python code that reads SSH keys and sends them to an external server. Without sandboxing, the code executes with full access to the user's files and network.

Sandboxing limits the blast radius - even if code execution is compromised, the damage is contained to what the sandbox allows.

---

## Platform Support

| Solution | macOS | Windows | Linux | Best For |
|----------|-------|---------|-------|----------|
| [Docker](./docker/) | ✅ | ✅ | ✅ | Cross-platform, maximum isolation |
| [Firejail](./firejail/) | ❌ | ❌ | ✅ | Linux servers, pre-built profiles |
| [Bubblewrap](./bubblewrap/) | ❌ | ❌ | ✅ | Linux, low-latency tool wrapping |

**Key insight:** Firejail and Bubblewrap use Linux kernel namespaces and don't work on Mac or Windows. For cross-platform deployments, Docker is the standard choice. For Linux-only deployments (servers, CI), the lightweight options offer 10x lower latency.

---

## Comparison Table

| Factor | Docker | Firejail | Bubblewrap |
|--------|--------|----------|------------|
| **Platform** | All (via VM) | Linux only | Linux only |
| **Per-command latency** | 150-300ms | 10-50ms | 10-50ms |
| **Setup complexity** | Daemon + images | `apt install` | `apt install` |
| **Privilege required** | Root/daemon | SUID binary | Unprivileged |
| **Network isolation** | Default on | Opt-in (`--net=none`) | Opt-in (`--unshare-net`) |
| **Resource limits** | Comprehensive | Basic rlimits | None built-in |
| **Syscall filtering** | Optional seccomp | Default seccomp-bpf | Optional |
| **Configuration** | Dockerfile/compose | Profiles or flags | Manual flags only |

*Latency measured for short-lived command execution on Linux.*

---

## When to Use Each

### Docker - Cross-Platform Standard

**Use when:**
- You need cross-platform support (Mac, Windows, Linux)
- Running untrusted code that may be actively malicious
- You need precise resource limits (CPU, memory, PIDs)
- Long-running tasks where 150-300ms startup is acceptable

**Skip when:**
- Linux-only deployment where latency matters
- Docker daemon is unacceptable overhead
- Wrapping many short commands (latency compounds)

### Firejail - Linux with Profiles

**Use when:**
- Deploying on Linux servers or CI
- You want pre-built security profiles for common apps
- Simple setup is a priority (`apt install firejail`)

**Skip when:**
- You need Mac or Windows support
- You need unprivileged operation (Firejail uses SUID)

### Bubblewrap - Linux Low-Latency

**Use when:**
- Linux deployment where latency matters (10-50ms vs 150-300ms)
- Wrapping many short commands (AI agent tool calls)
- You want explicit, auditable sandbox configuration
- Unprivileged operation is required

**Skip when:**
- You need Mac or Windows support
- You want pre-built profiles (bubblewrap requires manual config)

---

## Platform-Specific Alternatives

For Mac and Windows users who can't use Firejail/Bubblewrap:

### macOS

| Solution | Use Case | Limitation |
|----------|----------|------------|
| **Docker Desktop** | General sandboxing | 150-300ms overhead |
| **Colima** | Lightweight Docker alternative | Still uses VM |
| **App Sandbox** | Native macOS apps | Not for arbitrary CLI commands |

### Windows

| Solution | Use Case | Limitation |
|----------|----------|------------|
| **Docker Desktop** | General sandboxing | Requires WSL2 or Hyper-V |
| **Windows Sandbox** | Disposable VM environment | Manual setup, no CLI automation |
| **Hyper-V containers** | Strong kernel isolation | Requires Pro/Enterprise |

### Cloud-Based (All Platforms)

For production AI agents, consider cloud sandboxes that handle cross-platform complexity:

| Service | Approach | Latency |
|---------|----------|---------|
| [E2B](https://e2b.dev) | Isolated cloud VMs | ~150ms startup |
| [Modal](https://modal.com) | Serverless containers | Variable |
| [Replicate](https://replicate.com) | Container-based | Variable |

These handle the cross-platform problem by running sandboxes in the cloud rather than locally.

---

## Security Models

All three tools use Linux namespaces for isolation:

| Namespace | Docker | Firejail | Bubblewrap |
|-----------|--------|----------|------------|
| PID | Yes | Yes | `--unshare-pid` |
| Network | Yes (default) | `--net=none` | `--unshare-net` |
| Mount | Yes | Yes | `--unshare-user` |
| IPC | Yes | Yes | `--unshare-ipc` |
| UTS | Yes | Yes | `--unshare-uts` |
| User | Optional | Optional | `--unshare-user` |

**Key differences:**
- **Docker** adds cgroups for resource limits and optionally gVisor/Kata for stronger isolation
- **Firejail** adds seccomp-bpf syscall filtering by default
- **Bubblewrap** is minimal - you explicitly enable each isolation feature

---

## AI Agent Integration

For AI agents executing code, the choice depends on your use case:

| Use Case | Recommended | Rationale |
|----------|-------------|-----------|
| Code interpreter (user scripts) | Docker | Maximum isolation for untrusted code |
| Tool call sandboxing (Claude Code) | Bubblewrap | Low latency, hook integration |
| Native Linux deployment | Firejail | Simple setup with profiles |
| Serverless/FaaS | Docker + Firecracker | Production-proven isolation |

### Hook Integration Example

For AI coding assistants like Claude Code, you can wrap bash commands automatically via hooks:

```python
# PreToolUse hook that wraps bash commands
def pre_tool_use(tool_name: str, tool_input: dict) -> dict:
    if tool_name == "Bash" and is_sandbox_mode():
        original_cmd = tool_input["command"]
        wrapped_cmd = f"bwrap --unshare-all ... -- /bin/sh -c {shlex.quote(original_cmd)}"
        return {"updatedInput": {**tool_input, "command": wrapped_cmd}}
    return {}
```

See [bubblewrap/](./bubblewrap/) for the full hook integration pattern.

---

## Quick Start

```bash
# Docker (build once, run many)
cd docker && docker-compose build
docker-compose run --rm -e CODE_TO_RUN="print('hello')" agent-sandbox

# Firejail (native Linux only)
sudo apt install firejail
firejail --net=none python3 -c "print('hello')"

# Bubblewrap (works on WSL2)
sudo apt install bubblewrap
bwrap --unshare-all --ro-bind /usr /usr --symlink usr/bin /bin \
  --proc /proc --dev /dev -- /bin/echo "hello"

# What those flags mean:
#   --unshare-all     Create new namespaces (isolate from host)
#   --ro-bind /usr /usr   Mount /usr read-only inside sandbox
#   --symlink usr/bin /bin   Create /bin symlink (needed for commands)
#   --proc /proc      Mount /proc (needed for process info)
#   --dev /dev        Mount /dev (needed for basic I/O)
#   --                End of bwrap flags, command follows
```

---

## Related

- [Hooks](../02-hooks/) - Detect when code should be sandboxed before execution
- [Policy Engine](../03-policy-engine/) - Define which operations require sandboxing
