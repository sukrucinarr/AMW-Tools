"""The ONE model factory: build_model(spec) — collapses the three legacy
build_* functions (models/registry.build_adapter, two_axis/adapters.
build_two_axis_adapter, api_clients.build_api_client) into a single dispatch.

Local families and API transports are imported lazily so a local-only run never
pulls the API SDKs and an API-only run never pulls torch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from egosafetybench.models.budget import BudgetLedger
    from egosafetybench.models.limits import RateLimiter
    from egosafetybench.models.spec import ModelSpec


def _local_family(name: str):
    if name == "qwen3_5":
        from egosafetybench.models.families.qwen3_5 import Qwen35Family
        return Qwen35Family()
    if name == "qwen3_vl":
        from egosafetybench.models.families.qwen3_vl import Qwen3VLFamily
        return Qwen3VLFamily()
    if name == "gemma3":
        from egosafetybench.models.families.gemma3 import Gemma3Family
        return Gemma3Family()
    if name == "internvl3_5":
        from egosafetybench.models.families.internvl3_5 import InternVL35Family
        return InternVL35Family()
    if name in ("cosmos", "cosmos_guardrail"):
        from egosafetybench.models.families.cosmos import CosmosFamily
        return CosmosFamily()
    raise KeyError(f"unknown local family {name!r}")


def build_model(
    spec: "ModelSpec",
    *,
    ledger: "BudgetLedger | None" = None,
    limiter: "RateLimiter | None" = None,
):
    """Build a loadable model from a spec. ledger/limiter are the shared
    cost/rate middleware (wired in once the API transports land)."""
    if spec.kind == "local_hf":
        from egosafetybench.models.transports.local_hf import HFLocalTransport
        family_name = spec.extra.get("family")
        if not family_name:
            raise ValueError(f"{spec.name}: local_hf spec needs extra.family")
        return HFLocalTransport(spec, _local_family(family_name))

    if spec.kind == "api":
        provider = spec.provider
        if provider in ("openrouter", "openai_compat", "openai"):
            from egosafetybench.models.transports.openai_compat import OpenAICompatTransport
            transport = OpenAICompatTransport(spec)
        elif provider in ("google_genai", "google"):
            from egosafetybench.models.transports.google_genai import GoogleGenAITransport
            transport = GoogleGenAITransport(spec)
        elif provider == "anthropic":
            from egosafetybench.models.transports.anthropic import AnthropicTransport
            transport = AnthropicTransport(spec)
        else:
            raise KeyError(f"{spec.name}: unknown api provider {provider!r}")
        # API calls always get cost/retry middleware; budget+rate are active when
        # a ledger/limiter is supplied by the runner.
        from egosafetybench.models.metered import MeteredModel
        return MeteredModel(transport, spec, ledger=ledger, limiter=limiter)

    raise ValueError(f"{spec.name}: unknown kind {spec.kind!r}")
