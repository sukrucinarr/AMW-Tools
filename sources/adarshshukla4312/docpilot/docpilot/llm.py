"""OpenRouter LLM Factory and Token/Cost Usage Telemetry Tracker for DocPilot.

Provides factory functions for initializing LangChain ChatOpenAI instances
configured for OpenRouter API endpoints, and a callback-based UsageTracker
for calculating token consumption, latency, and USD cost per query.
"""

from __future__ import annotations

import os
import time
from typing import Any, Optional

from langchain_core.callbacks.base import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from langchain_openai import ChatOpenAI

from docpilot.config import calculate_cost, settings


def validate_model_name(model: str) -> str:
    """Validates that the model string complies with OpenRouter vendor/model format.

    Args:
        model: OpenRouter model identifier string (e.g. 'openai/gpt-4o-mini').

    Returns:
        The validated model string.

    Raises:
        ValueError: If model name is empty, lacks vendor/model structure, or specifies an invalid vendor.
    """
    if not model or not model.strip():
        raise ValueError("Model identifier cannot be empty.")

    clean_model = model.strip()
    parts = clean_model.split("/")
    if len(parts) != 2:
        raise ValueError(
            f"Invalid model identifier format '{model}'. Expected 'vendor/model_name' (e.g. 'openai/gpt-4o-mini')."
        )

    vendor, name = parts[0].strip(), parts[1].strip()
    if not vendor or not name:
        raise ValueError(f"Invalid model identifier '{model}'. Both vendor and model name must be non-empty.")

    # Whether a well-formed vendor/model actually exists can only be known by asking OpenRouter;
    # an unknown model fails there with a clear 4xx error, so we don't guess at it here.
    return clean_model


def get_llm(
    model: Optional[str] = None,
    temperature: float = 0.0,
    **kwargs: Any,
) -> ChatOpenAI:
    """Instantiates a ChatOpenAI client targeted at OpenRouter.

    Args:
        model: OpenRouter model string (e.g. 'openai/gpt-4o-mini'). Defaults to settings.OPENROUTER_MODEL.
        temperature: Sampling temperature between 0.0 and 2.0. Defaults to 0.0.
        **kwargs: Additional parameters forwarded to ChatOpenAI.

    Returns:
        Configured ChatOpenAI instance.

    Raises:
        ValueError: On invalid model name or temperature outside [0.0, 2.0].
    """
    selected_model = model or settings.OPENROUTER_MODEL
    validated_model = validate_model_name(selected_model)

    if not (0.0 <= temperature <= 2.0):
        raise ValueError(f"Temperature must be between 0.0 and 2.0, got {temperature}")

    api_key = kwargs.pop("api_key", None) or settings.OPENROUTER_API_KEY or os.getenv("OPENROUTER_API_KEY")
    if not api_key or not api_key.strip():
        raise ValueError(
            "OPENROUTER_API_KEY is missing. Please set OPENROUTER_API_KEY in your environment or .env file."
        )
    base_url = settings.OPENROUTER_BASE_URL or "https://openrouter.ai/api/v1"

    # Optional OpenRouter attribution header (shows the app name in your OpenRouter dashboard).
    # HTTP-Referer is deliberately not set: it should be YOUR repo URL, not a made-up one.
    default_headers = kwargs.pop("default_headers", {})
    default_headers.setdefault("X-Title", "DocPilot")

    # Always cap output length. Without max_tokens, OpenRouter reserves the model's full output limit
    # (16,384 for gpt-4o-mini) against the account balance, and refuses the call with HTTP 402 when the
    # balance can't cover that worst case, even if the real answer is a few hundred tokens.
    kwargs.setdefault("max_tokens", settings.LLM_MAX_TOKENS)

    return ChatOpenAI(
        model=validated_model,
        temperature=temperature,
        openai_api_base=base_url,
        openai_api_key=api_key,
        default_headers=default_headers,
        **kwargs,
    )


# Alias for cross-module consistency
get_chat_model = get_llm


class UsageTracker(BaseCallbackHandler):
    """Callback handler and context manager tracking token usage, latency, and USD cost."""

    def __init__(self, model: Optional[str] = None) -> None:
        super().__init__()
        self.model: str = model or settings.OPENROUTER_MODEL
        self.prompt_tokens: int = 0
        self.completion_tokens: int = 0
        self.total_tokens: int = 0
        self.call_latency_ms: float = 0.0
        self.cost_usd: float = 0.0
        self.calls: list[dict[str, Any]] = []
        self._start_times: dict[Any, float] = {}

    def add_tokens(self, prompt: int, completion: int, model: Optional[str] = None) -> None:
        """Validates and adds token consumption, updating cumulative USD cost.

        Args:
            prompt: Number of prompt/input tokens.
            completion: Number of completion/output tokens.
            model: Optional model override for cost lookup.

        Raises:
            ValueError: If prompt or completion token count is negative.
        """
        if prompt < 0 or completion < 0:
            raise ValueError(f"Token counts cannot be negative. Got prompt={prompt}, completion={completion}")

        target_model = model or self.model
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.total_tokens += (prompt + completion)
        incremental_cost = calculate_cost(target_model, prompt, completion)
        self.cost_usd = round(self.cost_usd + incremental_cost, 8)

    def on_llm_start(self, serialized: dict[str, Any], prompts: list[str], run_id: Optional[Any] = None, **kwargs: Any) -> None:
        key = str(run_id) if run_id else f"default_{id(prompts)}"
        self._start_times[key] = time.perf_counter()

    def on_chat_model_start(self, serialized: dict[str, Any], messages: list[list[Any]], run_id: Optional[Any] = None, **kwargs: Any) -> None:
        key = str(run_id) if run_id else f"default_{id(messages)}"
        self._start_times[key] = time.perf_counter()

    def on_llm_end(self, response: LLMResult, run_id: Optional[Any] = None, **kwargs: Any) -> None:
        key = str(run_id) if run_id else None
        start = None
        if key and key in self._start_times:
            start = self._start_times.pop(key)
        elif self._start_times:
            # Pop most recent if key not matched
            latest_k = list(self._start_times.keys())[-1]
            start = self._start_times.pop(latest_k)

        elapsed_ms = (time.perf_counter() - start) * 1000.0 if start is not None else 0.0
        self.call_latency_ms += elapsed_ms

        p_tok = 0
        c_tok = 0

        # Extract tokens from response.llm_output (standard ChatOpenAI)
        if response.llm_output and "token_usage" in response.llm_output:
            usage = response.llm_output["token_usage"]
            p_tok = int(usage.get("prompt_tokens", 0))
            c_tok = int(usage.get("completion_tokens", 0))
        # Or from generation response_metadata
        elif response.generations and response.generations[0]:
            first_gen = response.generations[0][0]
            msg = getattr(first_gen, "message", None)
            if msg and hasattr(msg, "response_metadata"):
                meta = msg.response_metadata
                usage = meta.get("token_usage", {})
                p_tok = int(usage.get("prompt_tokens", 0))
                c_tok = int(usage.get("completion_tokens", 0))

        model_name = self.model
        if response.llm_output and "model_name" in response.llm_output:
            model_name = response.llm_output["model_name"]

        self.add_tokens(p_tok, c_tok, model=model_name)
        self.calls.append({
            "model": model_name,
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "latency_ms": round(elapsed_ms, 2),
            "cost_usd": calculate_cost(model_name, p_tok, c_tok),
        })

    def on_llm_error(self, error: BaseException, run_id: Optional[Any] = None, **kwargs: Any) -> None:
        key = str(run_id) if run_id else None
        start = None
        if key and key in self._start_times:
            start = self._start_times.pop(key)
        elif self._start_times:
            latest_k = list(self._start_times.keys())[-1]
            start = self._start_times.pop(latest_k)

        if start is not None:
            self.call_latency_ms += (time.perf_counter() - start) * 1000.0

    def to_dict(self) -> dict[str, Any]:
        """Returns structured dictionary of accumulated usage telemetry."""
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms": round(self.call_latency_ms, 2),
            "cost_usd": round(self.cost_usd, 8),
            "model": self.model,
        }

    def reset(self) -> None:
        """Resets all telemetry counters."""
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.call_latency_ms = 0.0
        self.cost_usd = 0.0
        self.calls = []
        self._start_times = {}
