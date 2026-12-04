"""CLI entrypoint for sdr-memory: ``serve`` and ``call`` commands."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from sdr_memory.memory import MemoryDaemon
from sdr_memory.server import client_call, run_server

DEFAULT_DB = Path.home() / ".sdr-memory" / "memory.db"
DEFAULT_SOCK = Path("/tmp/sdr-memory.sock")


def main() -> None:
    """Parse CLI arguments and dispatch to serve or call."""
    parser = argparse.ArgumentParser(
        prog="sdr-memory",
        description="Long-term memory daemon using Sparse Distributed Representations.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Start the memory daemon on a Unix socket.")
    p_serve.add_argument("--db-path", type=Path, default=DEFAULT_DB, help="Path to SQLite database.")
    p_serve.add_argument("--socket-path", type=Path, default=DEFAULT_SOCK, help="Unix socket path.")

    p_call = sub.add_parser("call", help="Send a JSON request to a running daemon.")
    p_call.add_argument("--socket-path", type=Path, default=DEFAULT_SOCK, help="Unix socket path.")
    p_call.add_argument("--json", required=True, help='JSON payload, e.g. \'{"action":"stats"}\'')

    args = parser.parse_args()

    if args.cmd == "serve":
        daemon = MemoryDaemon(args.db_path)
        asyncio.run(run_server(args.socket_path, daemon))
        return

    if args.cmd == "call":
        payload = json.loads(args.json)
        resp = client_call(args.socket_path, payload)
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return


if __name__ == "__main__":
    main()
