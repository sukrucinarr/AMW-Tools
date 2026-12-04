"""Text embedding with multi-provider support."""

import logging
import time
from collections.abc import Callable
from typing import Any

from src.config import MemConfig

logger = logging.getLogger(__name__)


class Embedder:
    """Text to vector embedding."""

    def __init__(self, config: MemConfig, health_observer: Callable[..., None] | None = None) -> None:
        self.provider = config.embedder_provider
        self.model = config.embedder_model
        self.dims = config.embedding_dims
        self._health_observer = health_observer
        self._client = self._create_client(config)

    def _create_client(self, config: MemConfig) -> Any:
        if self.provider == "openai":
            from openai import OpenAI
            kwargs: dict[str, Any] = {"api_key": config.embedder_api_key}
            if config.embedder_base_url:
                kwargs["base_url"] = config.embedder_base_url
            return OpenAI(**kwargs)
        else:
            raise ValueError(f"Unknown embedder provider: {self.provider}")

    def embed(self, text: str) -> list[float]:
        """Return embedding vector for text."""
        started_at = time.monotonic()
        try:
            response = self._client.embeddings.create(model=self.model, input=text)
            embedding = response.data[0].embedding
            self._observe_health("ok", started_at)
            return embedding
        except Exception:
            self._observe_health("down", started_at, code="request_failed")
            raise

    def _observe_health(self, status: str, started_at: float, code: str | None = None) -> None:
        if not self._health_observer:
            return
        try:
            self._health_observer(
                component="embedder",
                operation="embed",
                status=status,
                code=code,
                latency_ms=(time.monotonic() - started_at) * 1000,
            )
        except Exception:
            return
