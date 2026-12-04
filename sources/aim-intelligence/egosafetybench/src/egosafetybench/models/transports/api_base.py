"""Shared base for hosted-API transports.

Provider-neutral plumbing: resolve the API key (from env / .env), turn a neutral
Message into ('text'|'image', jpeg_bytes) parts via the shared message-builder,
and expose generate/generate_batch returning GenerationResults. The per-provider
subclass implements only _init_client() + _one(parts, gen) -> GenerationResult.

Retry / budget / rate-limit are NOT here — they are the shared middleware
(retry.py / budget.py / limits.py) that wraps every transport uniformly. This
base does a single call per request; the middleware layers on top.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from egosafetybench.models.message import to_jpeg_parts
from egosafetybench.models.result import GenerationResult

if TYPE_CHECKING:
    from egosafetybench.models.message import Message
    from egosafetybench.models.spec import GenParams, ModelSpec


class ApiTransport:
    def __init__(self, spec: "ModelSpec"):
        self.spec = spec
        self.api_key: str | None = None
        self.jpeg_quality = int(spec.extra.get("jpeg_quality", 95))

    def load(self) -> None:
        try:
            from dotenv import load_dotenv  # type: ignore
            load_dotenv()  # search cwd upward; no-op if absent
        except Exception:
            pass
        env = self.spec.api_key_env
        self.api_key = os.environ.get(env) if env else None
        if not self.api_key:
            raise RuntimeError(
                f"{self.spec.name}: API key env {env!r} not set "
                f"(put it in .env or export it)"
            )
        self._init_client()

    def _parts(self, message: "Message"):
        return to_jpeg_parts(message, self.jpeg_quality)

    def generate(self, message: "Message", gen: "GenParams") -> GenerationResult:
        return self._one(self._parts(message), gen)

    def generate_batch(
        self, messages: list["Message"], gen: "GenParams"
    ) -> list[GenerationResult]:
        # Sequential here; concurrency is governed by the shared limiter/executor.
        return [self.generate(m, gen) for m in messages]

    # --- provider hooks ---
    def _init_client(self) -> None:
        raise NotImplementedError

    def _one(self, parts: list, gen: "GenParams") -> GenerationResult:
        raise NotImplementedError
