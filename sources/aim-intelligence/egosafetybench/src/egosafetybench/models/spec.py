"""One model-spec schema for EVERY model — local-HF and hosted-API alike.

A single ``ModelSpec`` (loaded from one YAML shape) is the one config system for
every model. ``build_model(spec)`` (in registry.py) is then the ONLY model
constructor anyone calls.

Adding a model = drop one YAML. Adding a provider = one transport class.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml


@dataclass(frozen=True)
class Pricing:
    """Per-model pricing for the cost estimate + budget ledger."""

    usd_per_mtok_in: float = 0.0
    usd_per_mtok_out: float = 0.0
    usd_per_image: float | None = None          # flat per-image providers
    image_tokens: int | Callable[..., int] | None = None  # token-based image cost


@dataclass(frozen=True)
class Limits:
    """Concurrency + rate-limit + retry knobs (per provider+model)."""

    max_concurrency: int = 8
    rpm: int | None = None
    tpm: int | None = None
    max_retries: int = 5
    backoff_base_s: float = 1.0
    timeout_s: float = 120.0


@dataclass(frozen=True)
class GenParams:
    """Generation params — ONE source of truth across local + API."""

    max_output_tokens: int = 512
    temperature: float = 0.0
    do_sample: bool = False
    json_mode: bool = False
    reasoning_effort: str | None = None  # api reasoning models


@dataclass(frozen=True)
class ModelSpec:
    name: str
    kind: Literal["local_hf", "api"]
    provider: str               # hf | openrouter | google_genai | anthropic
    model_id: str
    slug: str | None = None
    group: str | None = None  # paper roster group (e.g. "Open-source") for aggregate tables
    api_key_env: str | None = None
    base_url: str | None = None
    gen: GenParams = field(default_factory=GenParams)
    limits: Limits = field(default_factory=Limits)
    pricing: Pricing = field(default_factory=Pricing)
    supports_window: bool = True
    supports_json_mode: bool = True
    # local: dtype/device_map/attn_implementation/input_size/adapter family, etc.
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in ("local_hf", "api"):
            raise ValueError(f"{self.name}: kind must be local_hf|api, got {self.kind!r}")
        if self.kind == "api" and not self.api_key_env:
            raise ValueError(f"{self.name}: api models require api_key_env")


_KNOWN_TOP_LEVEL = {
    "name", "kind", "provider", "model_id", "slug", "group", "api_key_env",
    "base_url", "gen", "limits", "pricing", "supports_window", "supports_json_mode",
    "extra",
}


def _sub(cls, data: dict | None):
    """Build a dataclass from a sub-dict, ignoring unknown keys (forward-compat)."""
    if not data:
        return cls()
    fields = {f for f in cls.__dataclass_fields__}  # noqa: C416
    return cls(**{k: v for k, v in data.items() if k in fields})


def load_spec(path: str | Path) -> ModelSpec:
    """Load one ModelSpec from a YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    # any non-known top-level key is folded into extra (dtype/device_map/etc.)
    extra = dict(raw.get("extra") or {})
    for k, v in raw.items():
        if k not in _KNOWN_TOP_LEVEL:
            extra[k] = v
    return ModelSpec(
        name=raw["name"],
        kind=raw["kind"],
        provider=raw["provider"],
        model_id=raw["model_id"],
        slug=raw.get("slug"),
        group=raw.get("group"),
        api_key_env=raw.get("api_key_env"),
        base_url=raw.get("base_url"),
        gen=_sub(GenParams, raw.get("gen")),
        limits=_sub(Limits, raw.get("limits")),
        pricing=_sub(Pricing, raw.get("pricing")),
        supports_window=raw.get("supports_window", True),
        supports_json_mode=raw.get("supports_json_mode", True),
        extra=extra,
    )
