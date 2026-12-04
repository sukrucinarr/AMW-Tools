# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""AWS Bedrock Cohere embed-v4 embedding client.

Single backend. Tests that need offline determinism inject a fake
embedder into the consumer (e.g. ``Synthesizer(embedder=...)``).
"""

from __future__ import annotations

import json
from typing import Protocol

from skillevo.core.config import Config, get_config


class Embedder(Protocol):
    dim: int

    def embed(self, text: str) -> list[float]: ...

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Optional batch embed. Default falls back to per-text embed()."""
        return [self.embed(t) for t in texts]


class BedrockEmbedder:
    """AWS Bedrock embedding client for Cohere embed-v4.

    Cohere embed-v4 on Bedrock accepts a batch of texts with an
    ``input_type`` (``search_document`` / ``search_query``). Default
    is ``search_document`` because skill bodies are the documents; change
    via ``input_type`` kwarg on ``embed``. Dimension is discovered
    lazily on the first call.
    """

    def __init__(
        self,
        model_id: str = "global.cohere.embed-v4:0",
        region: str = "us-east-1",
        *,
        input_type: str = "search_document",
    ):
        try:
            import boto3  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "boto3 not installed; pip install 'skillevo[bedrock]'"
            ) from exc
        self.model_id = model_id
        self.region = region
        self.default_input_type = input_type
        self._client = boto3.client("bedrock-runtime", region_name=region)
        self.dim: int = 0

    def embed(self, text: str, *, input_type: str | None = None) -> list[float]:
        vecs = self._invoke([text or ""], input_type)
        return vecs[0]

    def embed_batch(
        self, texts: list[str], *, input_type: str | None = None
    ) -> list[list[float]]:
        """Batched embed — one Bedrock call for the whole list.

        Cohere embed-v4 caps at 96 texts per call; we chunk larger
        lists. Returned list is ordered to match input.
        """
        if not texts:
            return []
        CHUNK = 96
        out: list[list[float]] = []
        for i in range(0, len(texts), CHUNK):
            chunk = [t or "" for t in texts[i : i + CHUNK]]
            out.extend(self._invoke(chunk, input_type))
        return out

    def _invoke(
        self, texts: list[str], input_type: str | None
    ) -> list[list[float]]:
        body = {
            "texts": texts,
            "input_type": input_type or self.default_input_type,
        }
        resp = self._client.invoke_model(
            modelId=self.model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        payload = json.loads(resp["body"].read())
        embeddings = payload.get("embeddings") or payload.get("embedding")
        if isinstance(embeddings, dict):
            # Cohere embed-v4 sometimes wraps in {"float": [[...], ...]}.
            embeddings = embeddings.get("float") or next(iter(embeddings.values()))
        if not embeddings:
            raise RuntimeError(f"no embeddings in bedrock response: {payload!r}")
        # ``embeddings`` is expected to be a list of vectors (list of
        # list of floats). Normalise a single-vector legacy response
        # ([float, ...] instead of [[float, ...]]) for safety.
        if isinstance(embeddings[0], (int, float)):
            embeddings = [embeddings]
        vecs = [[float(x) for x in v] for v in embeddings]
        if len(vecs) != len(texts):
            raise RuntimeError(
                f"bedrock returned {len(vecs)} embeddings for {len(texts)} "
                f"texts (payload keys: {list(payload.keys())})"
            )
        self.dim = len(vecs[0])
        return vecs


_embedder: Embedder | None = None


def get_embedder(cfg: Config | None = None) -> Embedder:
    global _embedder
    if _embedder is not None:
        return _embedder
    cfg = cfg or get_config()
    _embedder = BedrockEmbedder(
        model_id=cfg.bedrock_embed_model_id,
        region=cfg.bedrock_region,
    )
    return _embedder


def reset_embedder() -> None:
    """Test helper: drop the cached singleton."""
    global _embedder
    _embedder = None
