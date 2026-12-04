# Firejail Sandbox

SUID-based sandboxing with pre-built security profiles.

**Platform:** Linux only (uses kernel namespaces)

**Best for:** Linux servers and CI environments where simple setup and low latency are priorities.

> **Note:** Firejail doesn't work on macOS or Windows. For cross-platform needs, use [Docker](../docker/).

---

## Files

| File | Purpose |
|------|---------|
| `sandbox.sh` | Wrapper script for sandboxed execution |
| `test_isolation.sh` | Verify network isolation is working |

---

## Quick Start

```bash
# Install
sudo apt install firejail

# Run with network isolation
firejail --net=none python3 -c "print('Hello from sandbox')"

# Run with profile (uses /etc/firejail/*.profile)
firejail --profile=python python3 script.py

# Use wrapper script
./sandbox.sh "curl https://example.com"  # Should fail - no network
```

---

## Key Flags

| Flag | Purpose |
|------|---------|
| `--net=none` | Disable all network access |
| `--noprofile` | Skip default profile (explicit config only) |
| `--private` | New /root and /home (empty) |
| `--private-tmp` | New /tmp (empty) |
| `--read-only=/path` | Make path read-only |
| `--whitelist=/path` | Only allow access to specific paths |
| `--caps.drop=all` | Drop all capabilities |
| `--seccomp` | Enable syscall filtering |

---

## Security Controls

Firejail provides multiple isolation layers:

| Layer | Default | Opt-in |
|-------|---------|--------|
| Namespaces (PID, mount, IPC) | Yes | - |
| Network isolation | No | `--net=none` |
| Seccomp syscall filter | Yes | `--seccomp.drop=...` |
| Capability dropping | Partial | `--caps.drop=all` |
| Filesystem whitelisting | No | `--whitelist` |

---

## Profiles

Firejail includes 900+ application profiles in `/etc/firejail/`:

```bash
# List available profiles
ls /etc/firejail/*.profile | head -20

# Run with specific profile
firejail --profile=python python3 script.py

# Run with no profile (manual config)
firejail --noprofile --net=none python3 script.py
```

---

## Python Integration

```python
import subprocess
import shlex

def run_in_firejail(command: str, timeout: int = 30) -> tuple[str, str, int]:
    """Run command in Firejail sandbox (native Linux only)."""
    wrapped = f"firejail --net=none --noprofile --quiet -- {command}"
    result = subprocess.run(
        wrapped,
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout
    )
    return result.stdout, result.stderr, result.returncode
```

---

## WSL2 Issue

On WSL2, Firejail incorrectly detects an "existing sandbox":

```bash
$ firejail --net=none curl https://example.com
Warning: an existing sandbox was detected. ...
<HTML response>  # Network NOT blocked!
```

**Root cause:** WSL2's `/proc/1/root` triggers Firejail's sandbox detection logic.

**Workaround:** Use [bubblewrap](../bubblewrap/) on WSL2 - it doesn't have this issue.

---

## Trade-offs

| Advantage | Disadvantage |
|-----------|--------------|
| 10-50ms latency | Broken on WSL2 |
| Pre-built profiles | SUID binary (attack surface) |
| Simple installation | Network isolation opt-in |
| Seccomp by default | Less flexible than bwrap |

For WSL2 compatibility, see [../bubblewrap/](../bubblewrap/).
