# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for BedrockLLMClient retry + fallback behavior.

We never hit AWS: we stub out ``boto3.client`` + ``botocore.config.Config``
before constructing the client so the entire call path stays in-process.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest


class _FakeClientError(Exception):
    def __init__(self, code: str, message: str = "boom"):
        super().__init__(f"{code}: {message}")
        self.response = {"Error": {"Code": code, "Message": message}}


class _FakeBedrockRuntime:
    def __init__(self, responses: list[Any]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _install_fake_boto(fake: _FakeBedrockRuntime) -> None:
    """Replace boto3 + botocore.config with minimal fakes for the duration of a test."""
    boto3_mod = types.ModuleType("boto3")
    boto3_mod.client = lambda *a, **kw: fake  # type: ignore[attr-defined]

    botocore_mod = types.ModuleType("botocore")
    config_mod = types.ModuleType("botocore.config")

    class _Cfg:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    config_mod.Config = _Cfg  # type: ignore[attr-defined]
    botocore_mod.config = config_mod  # type: ignore[attr-defined]

    sys.modules["boto3"] = boto3_mod
    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.config"] = config_mod


def _success_response(text: str = "hello") -> dict:
    return {
        "output": {
            "message": {"content": [{"text": text}]},
        },
        "usage": {"inputTokens": 4, "outputTokens": 5},
    }


@pytest.fixture()
def no_sleep(monkeypatch):
    import skillevo.llm.client as m

    monkeypatch.setattr(m.time, "sleep", lambda _s: None)
    yield


def test_success_on_first_attempt(no_sleep):
    fake = _FakeBedrockRuntime([_success_response("hi")])
    _install_fake_boto(fake)
    from skillevo.llm.client import BedrockLLMClient  # import after patch

    client = BedrockLLMClient(
        model_id="primary",
        region="us-east-1",
        fallback_model_id="fallback",
        max_retries=3,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    resp = client.complete("q", system="s")
    assert resp.text == "hi"
    assert resp.model_id == "primary"
    assert resp.used_fallback is False
    assert resp.attempts == 1
    assert len(fake.calls) == 1


def test_retries_then_succeeds_on_primary(no_sleep):
    fake = _FakeBedrockRuntime(
        [
            _FakeClientError("ThrottlingException"),
            _FakeClientError("ThrottlingException"),
            _success_response("ok"),
        ]
    )
    _install_fake_boto(fake)
    from skillevo.llm.client import BedrockLLMClient

    client = BedrockLLMClient(
        model_id="primary",
        region="us-east-1",
        max_retries=3,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    resp = client.complete("q")
    assert resp.text == "ok"
    assert resp.attempts == 3
    assert resp.used_fallback is False
    # all three calls go to primary
    assert all(c["modelId"] == "primary" for c in fake.calls)


def test_falls_back_after_primary_exhausts(no_sleep):
    fake = _FakeBedrockRuntime(
        [
            _FakeClientError("ThrottlingException"),
            _FakeClientError("ThrottlingException"),
            _FakeClientError("ThrottlingException"),
            _success_response("fallback-ok"),
        ]
    )
    _install_fake_boto(fake)
    from skillevo.llm.client import BedrockLLMClient

    client = BedrockLLMClient(
        model_id="primary",
        region="us-east-1",
        fallback_model_id="fallback",
        max_retries=3,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    resp = client.complete("q")
    assert resp.text == "fallback-ok"
    assert resp.model_id == "fallback"
    assert resp.used_fallback is True
    # 3 primary attempts + 1 fallback attempt
    assert [c["modelId"] for c in fake.calls] == [
        "primary",
        "primary",
        "primary",
        "fallback",
    ]


def test_non_retryable_error_bubbles_up(no_sleep):
    fake = _FakeBedrockRuntime(
        [_FakeClientError("AccessDeniedException")]
    )
    _install_fake_boto(fake)
    from skillevo.llm.client import BedrockLLMClient

    client = BedrockLLMClient(
        model_id="primary",
        region="us-east-1",
        fallback_model_id=None,
        max_retries=3,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    with pytest.raises(_FakeClientError):
        client.complete("q")
    # We did NOT retry a non-retryable error.
    assert len(fake.calls) == 1


def test_default_max_tokens_is_bumped():
    """Guardrail: the bumped default (8192) should be visible via config."""
    from skillevo.core.config import Config

    cfg = Config()
    assert cfg.bedrock_max_tokens >= 8192
    assert cfg.bedrock_fallback_model_id == "global.anthropic.claude-sonnet-4-6"


def test_temperature_dropped_for_opus_4_7(monkeypatch):
    """Opus 4.7 rejects inferenceConfig.temperature with a
    ValidationException. The client boundary must silently strip it
    so callers can uniformly pass a temperature without knowing the
    model family.
    """
    from skillevo.llm.client import BedrockLLMClient

    class _FakeBoto:
        def client(self, *a, **kw):
            return type("c", (), {"converse": lambda self, **rq: {}})()

    class _FakeCfg:
        def __init__(self, **kw): pass

    fake_boto = types.SimpleNamespace(client=lambda *a, **kw: None)
    monkeypatch.setitem(sys.modules, "boto3", fake_boto)
    monkeypatch.setitem(sys.modules, "botocore.config", types.SimpleNamespace(Config=_FakeCfg))

    opus = BedrockLLMClient(
        model_id="global.anthropic.claude-opus-4-7",
        region="us-east-1", max_tokens=8,
    )
    req = opus._build_request("x", None, {"temperature": 0.3, "top_p": 0.9})
    assert "temperature" not in req["inferenceConfig"]
    assert "topP" not in req["inferenceConfig"]

    sonnet = BedrockLLMClient(
        model_id="global.anthropic.claude-sonnet-4-6",
        region="us-east-1", max_tokens=8,
    )
    req2 = sonnet._build_request("x", None, {"temperature": 0.3, "top_p": 0.9})
    assert req2["inferenceConfig"]["temperature"] == 0.3
    assert req2["inferenceConfig"]["topP"] == 0.9
