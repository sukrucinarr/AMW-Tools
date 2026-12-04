# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""AWS Bedrock Converse-API LLM client.

Single backend. Exponential-backoff retries on transient errors; if
the primary model exhausts retries, one pass against a fallback model
with the same retry budget. Non-transient errors (access denied,
validation) bubble up immediately.

Primary defaults to ``global.anthropic.claude-opus-4-7``; fallback
defaults to ``global.anthropic.claude-sonnet-4-6``. Override via the
env vars read in ``Config``.

Tests that need offline determinism inject a canned ``LLMClient``
directly into the consumer (Synthesizer, Router, Critic, ...) — they
do NOT swap the backend. See ``tests/integration`` for examples.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Protocol

from skillevo.core.config import Config, get_config
from skillevo.observability.logger import get_logger

logger = get_logger("llm.client")


# Bedrock error codes we consider transient enough to retry.
_RETRYABLE_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "ServiceUnavailableException",
        "InternalServerException",
        "ModelErrorException",
        "ModelTimeoutException",
        "RequestTimeout",
        "RequestTimeoutException",
    }
)


@dataclass
class LLMResponse:
    text: str
    backend: str
    tokens_in: int = 0
    tokens_out: int = 0
    model_id: str | None = None
    used_fallback: bool = False
    attempts: int = 1


class LLMClient(Protocol):
    backend: str

    def complete(self, prompt: str, *, system: str | None = None, **kwargs) -> LLMResponse: ...


class BedrockLLMClient:
    backend = "bedrock"

    def __init__(
        self,
        model_id: str,
        region: str,
        *,
        max_tokens: int = 8192,
        fallback_model_id: str | None = None,
        max_retries: int = 3,
        retry_base_delay_s: float = 0.5,
        retry_max_delay_s: float = 8.0,
    ):
        try:
            import boto3  # type: ignore
            from botocore.config import Config as _BotoConfig  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "boto3 not installed; pip install 'skillevo[bedrock]'"
            ) from exc
        self.model_id = model_id
        self.region = region
        self.max_tokens = max_tokens
        self.fallback_model_id = fallback_model_id
        self.max_retries = max(1, max_retries)
        self.retry_base_delay_s = retry_base_delay_s
        self.retry_max_delay_s = retry_max_delay_s
        # Disable botocore's built-in retries so our own loop owns the policy.
        self._client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=_BotoConfig(
                retries={"max_attempts": 1, "mode": "standard"},
                read_timeout=120,
                connect_timeout=10,
            ),
        )

    def complete(
        self, prompt: str, *, system: str | None = None, **kwargs
    ) -> LLMResponse:
        request = self._build_request(prompt, system, kwargs)

        primary_err = self._try_model(request, self.model_id)
        if isinstance(primary_err, LLMResponse):
            return primary_err

        if not self.fallback_model_id:
            raise primary_err  # type: ignore[misc]

        logger.warning(
            "bedrock primary model %s failed (%s); trying fallback %s",
            self.model_id,
            type(primary_err).__name__,
            self.fallback_model_id,
        )
        fallback_err = self._try_model(
            request, self.fallback_model_id, is_fallback=True
        )
        if isinstance(fallback_err, LLMResponse):
            return fallback_err
        raise fallback_err  # type: ignore[misc]

    # ------------------------------------------------------------- internals

    def _build_request(
        self, prompt: str, system: str | None, kwargs: dict
    ) -> dict:
        kwargs = dict(kwargs)
        inference_cfg = {
            "maxTokens": int(kwargs.pop("max_tokens", self.max_tokens)),
        }
        # Some newer Claude models deprecate fine-grained sampling
        # controls — they reject any ``temperature`` / ``top_p`` in
        # ``inferenceConfig`` with a ValidationException. Drop them
        # silently so per-call-site defaults don't blow up the request.
        # Filtering happens here (the LLM boundary) rather than at the
        # caller so application code stays model-agnostic.
        temp = kwargs.pop("temperature", None)
        top_p = kwargs.pop("top_p", None)
        if _model_accepts_sampling(self.model_id):
            if temp is not None:
                inference_cfg["temperature"] = float(temp)
            if top_p is not None:
                inference_cfg["topP"] = float(top_p)
        request = {
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": inference_cfg,
        }
        if system:
            request["system"] = [{"text": system}]
        return request

    def _try_model(
        self, request: dict, model_id: str, *, is_fallback: bool = False
    ):
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._client.converse(modelId=model_id, **request)
            except Exception as exc:  # noqa: BLE001 — intentional broad catch
                last_err = exc
                if not _is_retryable(exc) or attempt == self.max_retries:
                    return exc
                delay = self._backoff_delay(attempt)
                logger.warning(
                    "bedrock converse attempt %d/%d on %s failed (%s); retrying in %.2fs",
                    attempt,
                    self.max_retries,
                    model_id,
                    _error_code(exc) or type(exc).__name__,
                    delay,
                )
                time.sleep(delay)
                continue

            content = response["output"]["message"]["content"]
            text = "".join(block.get("text", "") for block in content)
            usage = response.get("usage", {}) or {}
            return LLMResponse(
                text=text,
                backend=self.backend,
                tokens_in=int(usage.get("inputTokens", 0)),
                tokens_out=int(usage.get("outputTokens", 0)),
                model_id=model_id,
                used_fallback=is_fallback,
                attempts=attempt,
            )
        # Unreachable: loop returns on success or on terminal failure.
        return last_err  # pragma: no cover

    def _backoff_delay(self, attempt: int) -> float:
        # Full-jitter exponential backoff.
        exp = self.retry_base_delay_s * (2 ** (attempt - 1))
        capped = min(self.retry_max_delay_s, exp)
        return random.uniform(0, capped)


def _error_code(exc: Exception) -> str | None:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        err = resp.get("Error")
        if isinstance(err, dict):
            code = err.get("Code")
            if isinstance(code, str):
                return code
    return None


def _model_accepts_sampling(model_id: str) -> bool:
    """Whether this model's Converse API accepts ``temperature`` / ``top_p``.

    Anthropic deprecated fine-grained sampling controls starting with
    Claude Opus 4.7 — the Bedrock Converse endpoint rejects any
    ``inferenceConfig.temperature`` with a ValidationException. Sonnet
    4.6 and older still accept them. This guard lets application code
    pass ``temperature=0.2`` uniformly; the model boundary drops it
    when unsupported.
    """
    m = (model_id or "").lower()
    # Known-deprecated families. Extend as Anthropic drops more.
    if "claude-opus-4-7" in m:
        return False
    return True


def _is_retryable(exc: Exception) -> bool:
    code = _error_code(exc)
    if code and code in _RETRYABLE_ERROR_CODES:
        return True
    # botocore ReadTimeoutError / ConnectionError subclasses
    name = type(exc).__name__
    if name in {"ReadTimeoutError", "ConnectTimeoutError", "EndpointConnectionError"}:
        return True
    return False


_client: LLMClient | None = None


def get_llm_client(cfg: Config | None = None) -> LLMClient:
    global _client
    if _client is not None:
        return _client
    cfg = cfg or get_config()
    _client = BedrockLLMClient(
        model_id=cfg.bedrock_llm_model_id,
        region=cfg.bedrock_region,
        max_tokens=cfg.bedrock_max_tokens,
        fallback_model_id=cfg.bedrock_fallback_model_id or None,
        max_retries=cfg.bedrock_max_retries,
        retry_base_delay_s=cfg.bedrock_retry_base_delay_s,
        retry_max_delay_s=cfg.bedrock_retry_max_delay_s,
    )
    return _client


def reset_llm_client() -> None:
    """Test helper: drop the cached singleton."""
    global _client
    _client = None
