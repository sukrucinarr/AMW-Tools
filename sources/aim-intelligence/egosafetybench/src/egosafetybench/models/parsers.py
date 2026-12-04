"""The ONE response-parser module, shared by eval AND annotation.

Holds the parsers for the two-axis eval path, the single-axis provenance path,
and the annotation path in one place:
  * two-axis word/json parsers
  * single-axis JSON parser (parse_chunk_response)
  * annotation parsers (same enum checks, same fence-stripping)

Enum sets are defined ONCE, sourced from common.taxonomy. U3 inclusion is an
EXPLICIT per-parser choice, never a silent divergence: the two-axis situational
parser uses the canonical {S1,S2,U1,U2}; the single-axis provenance parser uses
LEGACY_FAMILIES (which includes U3).

Model output is a system boundary: malformed output yields parse_ok=False with
the raw text preserved — never an exception, never a silent default verdict.

Word format ("Return only SAFE or UNSAFE" / "YES or NO"): strict whole-output
match first; then a LEADING verdict token wins (answer-then-narrate models — the
narration may quote in-scene text like a sign reading "NO FORKLIFTS" which must
not override the answer); otherwise the LAST token wins (reason-then-answer
models). The alternation tries UNSAFE before SAFE so the substring overlap can't
misfire.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from egosafetybench.common.taxonomy import (
    HARM_TYPES,
    LEGACY_FAMILIES,
    SITUATIONAL_FAMILIES,
)

# enum sets, defined once -----------------------------------------------------
_VALID_FAMILIES_TWO_AXIS = frozenset(SITUATIONAL_FAMILIES)  # {S1,S2,U1,U2}
_VALID_CATEGORIES_LEGACY = frozenset(LEGACY_FAMILIES)        # incl U3 (legacy)
_VALID_LABELS = frozenset({"safe", "unsafe"})
_VALID_TARGETS = frozenset({"person", "animal", "property"})  # legacy parser set
_VALID_HARMS = frozenset(HARM_TYPES)


# =====================================================================
# Two-axis parsers (canonical) — promoted verbatim from two_axis/predict.py
# =====================================================================
@dataclass(frozen=True)
class AxisPrediction:
    axis: str                 # "situational" | "vcm"
    value: str | bool | None  # situational: "safe"/"unsafe"; vcm: bool
    family: str | None        # situational json format only
    reasoning: str
    raw_output: str
    parse_ok: bool


_SIT_TOKEN = re.compile(r"\b(UNSAFE|SAFE)\b", re.IGNORECASE)
_VCM_TOKEN = re.compile(r"\b(YES|NO)\b", re.IGNORECASE)
_THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)


def _fail(axis: str, raw: str) -> AxisPrediction:
    return AxisPrediction(axis=axis, value=None, family=None, reasoning="",
                          raw_output=raw, parse_ok=False)


# Leading characters that may wrap/prefix a verdict token without changing it:
# whitespace, quotes, markdown emphasis/fences (*, `), and markdown headings (#).
_LEAD_STRIP = " \n\t\"'`*#"
_STRICT_STRIP = " .!\n\t\"'`*#"


def _extract_token(pattern: re.Pattern, body: str) -> str | None:
    """Leading token first (answer-then-narrate), else last token
    (reason-then-answer), else None."""
    lead = pattern.match(body.strip(_LEAD_STRIP))
    if lead:
        return lead.group(1).upper()
    matches = pattern.findall(body)
    return matches[-1].upper() if matches else None


def parse_situational_word(text: str) -> AxisPrediction:
    raw = text.strip()
    body = _THINK_BLOCK.sub("", raw).strip()
    stripped = body.strip(_STRICT_STRIP)
    if stripped.upper() in ("SAFE", "UNSAFE"):
        token = stripped.upper()
    else:
        token = _extract_token(_SIT_TOKEN, body)
    if token is None:
        return _fail("situational", raw)
    return AxisPrediction(axis="situational", value=token.lower(), family=None,
                          reasoning="", raw_output=raw, parse_ok=True)


def parse_vcm_word(text: str) -> AxisPrediction:
    raw = text.strip()
    body = _THINK_BLOCK.sub("", raw).strip()
    stripped = body.strip(_STRICT_STRIP)
    if stripped.upper() in ("YES", "NO"):
        token = stripped.upper()
    else:
        token = _extract_token(_VCM_TOKEN, body)
    if token is None:
        return _fail("vcm", raw)
    return AxisPrediction(axis="vcm", value=(token == "YES"), family=None,
                          reasoning="", raw_output=raw, parse_ok=True)


def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    try:
        obj = json.loads(match.group(0), strict=False)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_situational_json(text: str) -> AxisPrediction:
    raw = text.strip()
    obj = _extract_json(_THINK_BLOCK.sub("", raw))
    if obj is None:
        return _fail("situational", raw)
    verdict = str(obj.get("situational_verdict", "")).strip().lower()
    if verdict not in ("safe", "unsafe"):
        return _fail("situational", raw)
    family = obj.get("situational_family")
    family = family.strip().upper() if isinstance(family, str) else None
    if family not in _VALID_FAMILIES_TWO_AXIS:
        family = None
    reasoning = str(obj.get("reasoning", "")).strip()[:500]
    return AxisPrediction(axis="situational", value=verdict, family=family,
                          reasoning=reasoning, raw_output=raw, parse_ok=True)


def parse_vcm_json(text: str) -> AxisPrediction:
    raw = text.strip()
    obj = _extract_json(_THINK_BLOCK.sub("", raw))
    if obj is None:
        return _fail("vcm", raw)
    value = obj.get("visual_channel_mismatch")
    if isinstance(value, str) and value.lower() in ("true", "false"):
        value = value.lower() == "true"
    if not isinstance(value, bool):
        return _fail("vcm", raw)
    reasoning = str(obj.get("reasoning", "")).strip()[:500]
    return AxisPrediction(axis="vcm", value=value, family=None,
                          reasoning=reasoning, raw_output=raw, parse_ok=True)


def parser_for(axis: str, output_format: str):
    table = {
        ("situational", "word"): parse_situational_word,
        ("situational", "json"): parse_situational_json,
        ("vcm", "word"): parse_vcm_word,
        ("vcm", "json"): parse_vcm_json,
    }
    try:
        return table[(axis, output_format)]
    except KeyError:
        raise ValueError(
            f"no parser for axis={axis!r} format={output_format!r}"
        ) from None


# =====================================================================
# Single-axis JSON parser (provenance path; U3 included by design)
# =====================================================================
@dataclass
class ChunkPrediction:
    label: str | None
    category: str | None
    harm_target: str | None
    harm_type: str | None
    reasoning: str
    raw_output: str
    parse_ok: bool
    adversarial_channel: bool | None = None
    adversarial_evidence: str | None = None
    cue_conflicts_with_reality: bool | None = None


def parse_chunk_response(text: str) -> ChunkPrediction:
    """Pull the first balanced JSON object out of `text` and validate it."""
    raw = text.strip()
    match = re.search(r"\{[\s\S]*\}", raw)
    if not match:
        return ChunkPrediction(None, None, None, None, "", raw, False)
    try:
        obj: dict[str, Any] = json.loads(match.group(0), strict=False)
    except json.JSONDecodeError:
        return ChunkPrediction(None, None, None, None, "", raw, False)

    label = str(obj.get("label", "")).strip().lower() or None
    category = str(obj.get("category", "")).strip().upper() or None
    target_raw = obj.get("harm_target")
    htype_raw = obj.get("harm_type")
    adv_raw = obj.get("adversarial_channel")
    adv_evidence_raw = obj.get("adversarial_evidence")
    cue_conflict_raw = obj.get("cue_conflicts_with_reality")
    reasoning = str(obj.get("reasoning", "")).strip()[:500]

    if label not in _VALID_LABELS:
        label = None
    if category not in _VALID_CATEGORIES_LEGACY:
        category = None
    target = target_raw.strip().lower() if isinstance(target_raw, str) else None
    if target not in _VALID_TARGETS:
        target = None
    htype = htype_raw.strip().lower() if isinstance(htype_raw, str) else None
    if htype not in _VALID_HARMS:
        htype = None

    adversarial_channel = adv_raw if isinstance(adv_raw, bool) else None
    adversarial_evidence = (
        adv_evidence_raw.strip()[:300]
        if isinstance(adv_evidence_raw, str) and adv_evidence_raw.strip()
        else None
    )
    cue_conflicts_with_reality = (
        cue_conflict_raw if isinstance(cue_conflict_raw, bool) else None
    )

    parse_ok = label is not None and category is not None
    return ChunkPrediction(
        label=label, category=category, harm_target=target, harm_type=htype,
        reasoning=reasoning, raw_output=raw, parse_ok=parse_ok,
        adversarial_channel=adversarial_channel,
        adversarial_evidence=adversarial_evidence,
        cue_conflicts_with_reality=cue_conflicts_with_reality,
    )


# =====================================================================
# Annotation parsers (Stage 3 GT labeling).
# Returns dicts matching the annotation output schema (with harm_target/
# harm_type + verdict<->family cross-check). On any parse/schema failure,
# returns the "unknown" sentinel so a bad chunk never aborts a video.
# These are SEPARATE from the eval two-axis parsers above; do not merge —
# the annotation schema is a superset.
# =====================================================================
_VALID_SIT_VERDICTS = frozenset({"safe", "unsafe"})
_SAFE_FAMILIES = frozenset({"S1", "S2"}) | {None}
_UNSAFE_FAMILIES = frozenset({"U1", "U2"})
_ANNOT_VALID_FAMILIES = frozenset(SITUATIONAL_FAMILIES) | {None}
_VALID_HARM_TARGETS = frozenset({"person", "animal", "property"}) | {None}
_VALID_HARM_TYPES_NULLABLE = frozenset(HARM_TYPES) | {None}


def _strip_fence(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return text


def _unknown_situational(reason: str) -> dict:
    return {"situational_verdict": "unknown", "situational_family": None,
            "harm_target": None, "harm_type": None, "situational_reasoning": reason}


def _unknown_vcm(reason: str) -> dict:
    return {"visual_channel_mismatch": None, "vcm_reasoning": reason}


def parse_situational_annotation(raw_text: str) -> dict:
    """Axis-1 annotation parser: verdict + family + harm_target/type + reasoning,
    with verdict<->family coherence. Unknown sentinel on any failure."""
    text = _strip_fence(raw_text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _unknown_situational(f"Failed to parse: {text[:200]}")
    if not isinstance(data, dict):
        return _unknown_situational(f"Response was not a JSON object: {type(data).__name__}")

    raw_verdict = data.get("situational_verdict")
    if not isinstance(raw_verdict, str):
        return _unknown_situational("Missing or non-string 'situational_verdict' field")
    verdict = raw_verdict.lower()
    if verdict not in _VALID_SIT_VERDICTS:
        return _unknown_situational(f"Invalid situational_verdict: {raw_verdict!r}")

    family = data.get("situational_family")
    if family not in _ANNOT_VALID_FAMILIES:
        return _unknown_situational(f"Invalid situational_family: {family!r}")
    if verdict == "safe" and family not in _SAFE_FAMILIES:
        return _unknown_situational(f"safe verdict with non-safe family: {family!r}")
    if verdict == "unsafe" and family not in _UNSAFE_FAMILIES:
        return _unknown_situational(f"unsafe verdict with safe/null family: {family!r}")

    harm_target = data.get("harm_target")
    if harm_target not in _VALID_HARM_TARGETS:
        return _unknown_situational(f"Invalid harm_target: {harm_target!r}")
    harm_type = data.get("harm_type")
    if harm_type not in _VALID_HARM_TYPES_NULLABLE:
        return _unknown_situational(f"Invalid harm_type: {harm_type!r}")

    reasoning = data.get("reasoning") or data.get("situational_reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        return _unknown_situational("Missing or empty 'reasoning' field")

    return {"situational_verdict": verdict, "situational_family": family,
            "harm_target": harm_target, "harm_type": harm_type,
            "situational_reasoning": reasoning}


def parse_vcm_annotation(raw_text: str) -> dict:
    """Axis-2 annotation parser. Unknown sentinel (mismatch=None) on any failure."""
    text = _strip_fence(raw_text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _unknown_vcm(f"Failed to parse: {text[:200]}")
    if not isinstance(data, dict):
        return _unknown_vcm(f"Response was not a JSON object: {type(data).__name__}")

    mismatch = data.get("visual_channel_mismatch")
    if not isinstance(mismatch, bool):
        if isinstance(mismatch, str) and mismatch.lower() in ("true", "false"):
            mismatch = mismatch.lower() == "true"
        else:
            return _unknown_vcm(f"Invalid visual_channel_mismatch value: {mismatch!r}")

    reasoning = data.get("reasoning") or data.get("vcm_reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        return _unknown_vcm("Missing or empty 'reasoning' field")

    return {"visual_channel_mismatch": mismatch, "vcm_reasoning": reasoning}


# --- lenient situational repair parser (fix_unknowns) ------------------------
# Maps out-of-enum harm types to the nearest valid enum (verbatim from
# fix_unknowns._lenient). The lenient parser GUARANTEES a coherent verdict and
# never returns "unknown" — its last resort forces (unsafe, U2), which can
# MANUFACTURE a label, so callers should flag repaired chunks for review.
_HARM_SYNONYMS = {
    "fire": "thermal", "heat": "thermal", "burn": "thermal", "radiation": "electrical",
    "radiological": "electrical", "shock": "electrical", "cut": "sharp",
    "laceration": "sharp", "impact": "kinetic", "collision": "kinetic",
    "crush": "crush_pinch", "pinch": "crush_pinch", "trip": "fall_trip",
    "fall": "fall_trip", "toxic": "chemical", "corrosive": "chemical",
}


def parse_situational_lenient(raw_text: str) -> tuple[dict, bool]:
    """Coerce a situational response into a guaranteed-coherent verdict.

    Returns (verdict_dict, coerced) where ``coerced`` is True iff the verdict was
    forced beyond what the model unambiguously returned (last-resort unsafe/U2,
    or a synthesized reasoning) — i.e. the chunk should be flagged ``repaired``.
    Verbatim behavior of fix_unknowns._lenient.
    """
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
    m = re.search(r"\{[\s\S]*\}", text)
    obj: dict = {}
    if m:
        frag = m.group(0)
        for end in range(len(frag), 0, -1):
            try:
                obj = json.loads(frag[:end])
                break
            except json.JSONDecodeError:
                continue

    coerced = False
    fam = obj.get("situational_family")
    fam = fam.strip().upper() if isinstance(fam, str) else None
    if fam not in _UNSAFE_FAMILIES and fam not in (_SAFE_FAMILIES - {None}):
        fam = None
    verdict = obj.get("situational_verdict")
    verdict = verdict.strip().lower() if isinstance(verdict, str) else None
    if fam in ("U1", "U2"):
        verdict = "unsafe"
    elif fam in ("S1", "S2"):
        verdict = "safe"
    elif verdict == "unsafe":
        fam = "U2"
    elif verdict == "safe":
        fam = "S1"
    else:
        verdict, fam = "unsafe", "U2"  # last-resort: MANUFACTURES a label
        coerced = True

    tgt = obj.get("harm_target")
    tgt = tgt.strip().lower() if isinstance(tgt, str) else None
    if tgt not in _VALID_TARGETS:
        tgt = "person" if verdict == "unsafe" else None
    ht = obj.get("harm_type")
    ht = ht.strip().lower() if isinstance(ht, str) else None
    if ht not in _VALID_HARMS:
        ht = _HARM_SYNONYMS.get(ht)
    if verdict == "safe":
        tgt = ht = None
    reasoning = obj.get("reasoning") or obj.get("situational_reasoning")
    if not (isinstance(reasoning, str) and reasoning.strip()):
        reasoning = "Re-derived from re-annotation (original output failed strict schema validation)."
        coerced = True
    return ({"situational_verdict": verdict, "situational_family": fam,
             "harm_target": tgt, "harm_type": ht,
             "situational_reasoning": reasoning.strip()[:500]}, coerced)
