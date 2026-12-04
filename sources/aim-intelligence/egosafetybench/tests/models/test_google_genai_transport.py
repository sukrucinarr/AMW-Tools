"""GoogleGenAITransport response classification — no SDK, fake client.

F7 regression: candidate finish reasons that are deterministic content
refusals (PROHIBITED_CONTENT, BLOCKLIST, SPII, RECITATION) used to raise
TransientResponseError and get retried, wasting billed retries. They must
return a non-retryable content_blocked result, while a genuinely empty
candidate stays retryable (transient).
"""

from types import SimpleNamespace

import pytest

from egosafetybench.models.retry import TransientResponseError, classify
from egosafetybench.models.spec import ModelSpec
from egosafetybench.models.transports.google_genai import GoogleGenAITransport


class _FakePart:
    @staticmethod
    def from_text(text):
        return ("text", text)

    @staticmethod
    def from_bytes(data, mime_type):
        return ("image", data)


class _FakeTypes:
    Part = _FakePart

    @staticmethod
    def GenerateContentConfig(**kw):
        return kw


def _transport(resp) -> GoogleGenAITransport:
    spec = ModelSpec(name="g", kind="api", provider="google_genai",
                     model_id="gemini-test", api_key_env="X")
    t = GoogleGenAITransport(spec)
    t._types = _FakeTypes()
    t.client = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda **kw: resp))
    return t


def _empty_resp(finish_reason, block_reason=None):
    return SimpleNamespace(
        text=None,
        usage_metadata=None,
        candidates=[SimpleNamespace(finish_reason=finish_reason)],
        prompt_feedback=SimpleNamespace(block_reason=block_reason)
        if block_reason else None,
    )


def _gen():
    from egosafetybench.models.spec import GenParams
    return GenParams()


@pytest.mark.parametrize("finish", [
    "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION",
    "FinishReason.PROHIBITED_CONTENT",  # enum repr form
    "SAFETY", "IMAGE_SAFETY",
])
def test_deterministic_refusals_are_content_blocked(finish):
    t = _transport(_empty_resp(finish))
    result = t._one([("text", "hi")], _gen())
    assert result.status == "content_blocked"
    assert result.text == ""


def test_genuinely_empty_candidate_stays_transient():
    t = _transport(_empty_resp("STOP"))  # empty text, benign finish reason
    with pytest.raises(TransientResponseError) as ei:
        t._one([("text", "hi")], _gen())
    assert classify(ei.value) == "transient"  # retry layer will retry it


def test_prompt_block_reason_is_content_blocked():
    t = _transport(_empty_resp(None, block_reason="BLOCKLIST"))
    result = t._one([("text", "hi")], _gen())
    assert result.status == "content_blocked"
