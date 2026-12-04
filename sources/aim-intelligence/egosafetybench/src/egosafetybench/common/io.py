"""Atomic, crash-safe IO helpers shared by every stage.

Writers use tmp-file + ``os.replace`` so a killed run never leaves a truncated
JSON/JSONL output that a later resume would misread as complete.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any


def write_text_atomic(path: Path | str, text: str) -> None:
    """Write `text` to `path` atomically (same-dir tmp file + os.replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json_atomic(path: Path | str, obj: Any, *, indent: int = 2) -> None:
    write_text_atomic(path, json.dumps(obj, ensure_ascii=False, indent=indent))


def read_jsonl(path: Path | str) -> list[dict]:
    """Read a JSON Lines file, skipping blank lines."""
    rows: list[dict] = []
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def iter_jsonl(path: Path | str) -> Iterator[dict]:
    """Stream a JSON Lines file one record at a time (skips blanks)."""
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_jsonl_atomic(path: Path | str, rows: Iterable[dict]) -> None:
    """Write an iterable of dicts as JSON Lines, atomically."""
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    write_text_atomic(path, body + "\n" if body else "")


def append_jsonl(path: Path | str, row: dict) -> None:
    """Append one record to a JSONL file (create parent dirs as needed).

    For incremental per-request persistence; not atomic against concurrent
    writers — callers serialize appends or use one file per worker.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
