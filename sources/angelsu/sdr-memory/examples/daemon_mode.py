#!/usr/bin/env python3
"""Example: run sdr-memory as a Unix socket daemon and make client calls.

Usage:
    # Terminal 1 — start the daemon:
    python examples/daemon_mode.py serve

    # Terminal 2 — send requests:
    python examples/daemon_mode.py call '{"action":"ping"}'
    python examples/daemon_mode.py call '{"action":"store","text":"database timeout on primary replica","metadata":{"source":"demo"}}'
    python examples/daemon_mode.py call '{"action":"query","text":"timeout","limit":3}'
    python examples/daemon_mode.py call '{"action":"stats"}'
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from tempfile import mkdtemp

from sdr_memory.memory import MemoryDaemon
from sdr_memory.server import client_call, run_server

DEMO_SOCK = Path("/tmp/sdr-memory-demo.sock")
DEMO_DB = Path(mkdtemp()) / "demo.db"


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "serve":
        print(f"Starting daemon (db={DEMO_DB}, sock={DEMO_SOCK})")
        daemon = MemoryDaemon(DEMO_DB)
        asyncio.run(run_server(DEMO_SOCK, daemon))

    elif cmd == "call":
        if len(sys.argv) < 3:
            print("Usage: daemon_mode.py call '<json>'")
            sys.exit(1)
        payload = json.loads(sys.argv[2])
        resp = client_call(DEMO_SOCK, payload)
        print(json.dumps(resp, indent=2, ensure_ascii=False))

    else:
        print(f"Unknown command: {cmd}")
        print("Use 'serve' or 'call'")
        sys.exit(1)


if __name__ == "__main__":
    main()
