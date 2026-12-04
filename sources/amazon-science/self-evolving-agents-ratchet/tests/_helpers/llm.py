# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Deterministic offline LLM + Embedder for tests.

Neither ships with the production package — Bedrock is the only
production backend. Tests that want offline determinism inject these
directly.
"""

from __future__ import annotations

import hashlib
import json

from skillevo.llm.client import LLMClient, LLMResponse  # noqa: F401 (re-export)


class StubLLMClient:
    """Routes each call by the system-prompt opener and returns a
    plausible-shaped response for that call. No network."""

    backend = "stub"

    def complete(self, prompt, *, system=None, **kwargs):
        digest = hashlib.sha1(
            json.dumps([system, prompt, sorted(kwargs.items())]).encode()
        ).hexdigest()[:8]
        sys_lower = (system or "").lower()
        if "route one coding task" in sys_lower:
            text = "NONE"
        elif "pick one attribution" in sys_lower:
            text = _stub_verdict(digest)
        elif "write authoring advice" in sys_lower:
            text = _stub_metaskill(prompt, digest)
        elif "write one" in sys_lower and "guidance skill" in sys_lower:
            text = _stub_skill(digest)
        else:
            text = f"stub-response-{digest}"
        return LLMResponse(
            text=text,
            backend=self.backend,
            tokens_in=len(prompt.split()),
            tokens_out=len(text.split()),
        )


class HashEmbedder:
    """Deterministic hashing-trick embedder. L2-normalised vectors."""

    def __init__(self, dim: int = 64):
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in (text or "").lower().split():
            h = int(hashlib.md5(token.encode()).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 1) & 1 else -1.0
            vec[idx] += sign
        norm = sum(v * v for v in vec) ** 0.5 or 1.0
        return [v / norm for v in vec]


def _stub_skill(digest: str) -> str:
    return (
        f"id: auto_skill_{digest}\n"
        f"name: auto_skill_{digest}\n"
        f"version: 0.1.0\n"
        f"description: auto-synthesised from failure trace\n"
        f"signals_match: [stub]\n"
        f"intent: stub guidance\n"
        f"status: active\n"
        f"guidance:\n"
        f"  applies_when: stub failure cluster\n"
        f"  key_insight: test-only placeholder guidance\n"
    )


def _stub_verdict(digest: str) -> str:
    return (
        "attribution: neutral\n"
        "confidence: low\n"
        f"pattern: stub-{digest}\n"
        "reason: stub critic verdict.\n"
    )


def _stub_metaskill(prompt: str, digest: str) -> str:
    suite = ""
    for line in (prompt or "").splitlines():
        if line.strip().lower().startswith("target suite:"):
            suite = line.split(":", 1)[1].strip()
            break
    return (
        "---\n"
        f"id: auto_meta_{digest}\n"
        "description: stub meta-skill used in offline tests\n"
        f"suite: {suite}\n"
        "status: candidate\n"
        "---\n"
        "## Do\n"
        "- Name the trap the failing runs hit.\n"
        "- Put at least one pitfall drawn from the trace.\n\n"
        "## Don't\n"
        "- Restate the problem.\n"
        "- Use vague preconditions.\n"
    )
