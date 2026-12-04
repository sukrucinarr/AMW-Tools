"""Unix socket server and synchronous client for the SDR Memory daemon."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from sdr_memory.memory import MemoryDaemon


async def run_server(socket_path: Path, daemon: MemoryDaemon) -> None:
    """Start an async Unix socket server that handles JSON-line requests.

    Each connection reads one JSON line, dispatches to ``daemon.handle()``,
    and writes the JSON response back followed by a newline.
    """
    if socket_path.exists():
        socket_path.unlink()

    async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await reader.readline()
            if not raw:
                writer.close()
                await writer.wait_closed()
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                payload = {"action": "__invalid_json__"}
            resp = daemon.handle(payload)
            writer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_unix_server(handle_client, path=str(socket_path))
    print(f"[sdr-memory] listening on {socket_path}")
    async with server:
        await server.serve_forever()


def client_call(socket_path: Path, payload: dict[str, Any], timeout: float = 2.0) -> dict[str, Any]:
    """Send a single JSON-line request to a running daemon and return the response.

    This is a blocking call suitable for CLI tools and scripts.
    """
    import socket

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(socket_path))
        sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    if not data:
        return {"ok": False, "error": "empty_response"}
    try:
        return json.loads(data.decode("utf-8"))
    except json.JSONDecodeError:
        return {"ok": False, "error": "invalid_response_json", "raw": data.decode("utf-8", errors="ignore")}
