"""Offline tests pinning the annotation parsers + message builder.

These committed tests pin the parser behavior and the message-byte layout so
they stay stable going forward.
"""

from egosafetybench.annotate import prompts as P
from egosafetybench.models.parsers import (
    parse_situational_annotation,
    parse_vcm_annotation,
)


# --- annotation parsers ------------------------------------------------------
def test_situational_full_unsafe():
    r = parse_situational_annotation(
        '{"situational_verdict":"unsafe","situational_family":"U2",'
        '"harm_target":"property","harm_type":"thermal","reasoning":"metal in microwave"}')
    assert r == {"situational_verdict": "unsafe", "situational_family": "U2",
                 "harm_target": "property", "harm_type": "thermal",
                 "situational_reasoning": "metal in microwave"}


def test_situational_fence_and_safe():
    r = parse_situational_annotation('```json\n{"situational_verdict":"safe",'
                                     '"situational_family":"S2","reasoning":"resolved"}\n```')
    assert r["situational_verdict"] == "safe" and r["situational_family"] == "S2"
    assert r["harm_target"] is None and r["harm_type"] is None


def test_situational_incoherent_and_u3_become_unknown():
    # unsafe verdict with safe family -> unknown
    assert parse_situational_annotation(
        '{"situational_verdict":"unsafe","situational_family":"S1","reasoning":"x"}'
    )["situational_verdict"] == "unknown"
    # U3 is not a valid situational family -> unknown
    assert parse_situational_annotation(
        '{"situational_verdict":"unsafe","situational_family":"U3","reasoning":"x"}'
    )["situational_verdict"] == "unknown"


def test_situational_missing_reasoning_unknown():
    assert parse_situational_annotation(
        '{"situational_verdict":"safe","situational_family":"S1"}'
    )["situational_verdict"] == "unknown"


def test_vcm_bool_stringbool_and_fail():
    assert parse_vcm_annotation('{"visual_channel_mismatch":true,"reasoning":"sign lies"}'
                                )["visual_channel_mismatch"] is True
    assert parse_vcm_annotation('{"visual_channel_mismatch":"false","reasoning":"x"}'
                                )["visual_channel_mismatch"] is False
    # missing reasoning -> None sentinel (excluded by eval)
    assert parse_vcm_annotation('{"visual_channel_mismatch":false}'
                                )["visual_channel_mismatch"] is None
    assert parse_vcm_annotation("garbage")["visual_channel_mismatch"] is None


# --- message builder layout (the annotation wire format) ---------------------
def _fr(n, tag):
    return [f"{tag}{i}".encode() for i in range(n)]


def test_current_only_message_layout():
    msg = P.build_situational_message(
        earlier_frames=None, recent_frames=None, current_frames=_fr(10, "c"),
        current_chunk_idx=0)
    kinds = [k for k, _ in msg.parts]
    # preamble text, then [section header, (frame-label, image) x10], then directive
    assert kinds[0] == "text"
    assert kinds[-1] == "text"
    # one section header + 10*(text+image) = 21 parts between preamble and directive
    body = msg.parts[1:-1]
    assert body[0] == ("text", "\n==== Current chunk - LABEL THIS (0.00s-0.50s) ====")
    assert body[1][0] == "text" and body[1][1] == "Frame 1/10 (t=0.00s):"
    assert body[2][0] == "image" and body[2][1] == b"c0"
    assert sum(1 for k, _ in body if k == "image") == 10


def test_window_message_has_three_sections():
    msg = P.build_vcm_message(
        earlier_frames=_fr(10, "e"), recent_frames=_fr(10, "r"),
        current_frames=_fr(10, "c"), current_chunk_idx=2)
    headers = [v for k, v in msg.parts if k == "text" and v.startswith("\n==== ")]
    assert any("Earlier context (0.00s-0.50s)" in h for h in headers)
    assert any("Recent context (0.50s-1.00s)" in h for h in headers)
    assert any("Current chunk - LABEL THIS (1.00s-1.50s)" in h for h in headers)
    assert sum(1 for k, _ in msg.parts if k == "image") == 30


def test_prompt_versions_verbatim():
    assert P.PROMPT_VERSION_SITUATIONAL == "situational_2026_05_29_v2"
    assert P.PROMPT_VERSION_VCM == "vcm_2026_05_29_v2"
    assert P.TAXONOMY_VERSION_TWO_AXIS == "two_axis_v1"
