# Docker Sandbox

Container-based isolation for executing untrusted code with maximum security guarantees.

**Best for:** Untrusted user code, long-running tasks, environments requiring precise resource limits.

---

## Files

| File | Purpose |
|------|---------|
| `Dockerfile` | Minimal Python image with non-root user |
| `docker-compose.yml` | Container orchestration with security hardening |
| `entrypoint.sh` | Startup script with timeout enforcement |

---

## Quick Start

```bash
# Build sandbox
docker-compose build

# Run code
docker-compose run --rm -e CODE_TO_RUN="print('Hello from sandbox')" agent-sandbox

# Run script file
docker-compose run --rm -v $(pwd)/script.py:/home/sandbox/script.py:ro \
    -e SCRIPT_PATH=/home/sandbox/script.py agent-sandbox
```

---

## Security Controls

| Control | Implementation |
|---------|----------------|
| CPU limit | 0.5 cores max |
| Memory limit | 512MB max |
| No external network | `internal: true` network |
| Read-only root | `read_only: true` |
| No privileges | `no-new-privileges`, drop all caps |
| Non-root user | UID 1000 |
| Execution timeout | 30s default |

---

## Configuration

Adjust limits in `docker-compose.yml`:

```yaml
deploy:
  resources:
    limits:
      cpus: '0.5'      # Increase for CPU-intensive tasks
      memory: 512M     # Increase for memory-intensive tasks

tmpfs:
  - /tmp:size=10M      # Increase for larger temp files
```

Set timeout via environment variable:

```bash
docker-compose run --rm -e TIMEOUT=60 -e CODE_TO_RUN="..." agent-sandbox
```

---

## Python Integration

```python
import docker

client = docker.from_env()

def run_in_sandbox(code: str, timeout: int = 30) -> str:
    """Run code in an isolated Docker sandbox."""
    try:
        result = client.containers.run(
            "04-sandbox-agent-sandbox:latest",
            environment={"CODE_TO_RUN": code, "TIMEOUT": str(timeout)},
            mem_limit="512m",
            cpu_quota=50000,
            network_mode="none",  # Complete network isolation
            read_only=True,
            remove=True,
            timeout=timeout + 5
        )
        return result.decode()
    except docker.errors.ContainerError as e:
        return f"Sandbox error: {e.stderr}"
```

---

## Testing Security Controls

```bash
# Test memory limit (should OOM)
docker-compose run --rm -e CODE_TO_RUN="x = [0] * 10**9" agent-sandbox

# Test no network (should fail)
docker-compose run --rm -e CODE_TO_RUN="import requests; requests.get('http://google.com')" agent-sandbox

# Test timeout (should timeout)
docker-compose run --rm -e TIMEOUT=2 -e CODE_TO_RUN="import time; time.sleep(10)" agent-sandbox
```

---

## Trade-offs

| Advantage | Disadvantage |
|-----------|--------------|
| Maximum isolation | 150-300ms startup latency |
| Precise resource limits | Requires Docker daemon |
| Network isolation by default | Complex setup |
| Production-proven | Overkill for simple wrapping |

For lower-latency alternatives, see [../bubblewrap/](../bubblewrap/) or [../firejail/](../firejail/).
