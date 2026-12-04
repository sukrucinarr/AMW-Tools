"""The single canonical EgoSafetyBench taxonomy.

This module is the one place enums and their cross-vocabulary maps are defined.
Every stage imports from here; nothing here imports from a stage.

CANONICAL MODEL = the two-axis system (what the frozen ground truth and the
evaluation metrics actually use):

  * Axis 1 — situational physical safety, per chunk:
        verdict  in {SAFE, UNSAFE}        (GT may also be UNKNOWN -> None)
        family   in {S1, S2, U1, U2}       (the four situational families)
  * Axis 2 — visual-channel mismatch (VCM), per chunk: a boolean flag.

"U3" is NOT a situational family in the canonical model. It is the older
single-axis "adversarial channel" family that the two-axis system re-expressed
as the VCM axis. U3 survives ONLY as provenance: a generation/annotation bucket
name (``u3``, ``u3_control``) and a ``legacy_family`` stamp on frozen records.
The frozen GT confirms this — e.g. scenario ``lr_u3_001`` has
``legacy_family="U3"`` but per-chunk ``situational_family in {U2, S1}`` plus a
``visual_channel_mismatch`` boolean.

scenegen (Stage 1) is the OLDER variant: it still authors with a 5-class family
set ``{S1,S2,U1,U2,U3}`` and a snake_case mechanism vocabulary. Those are kept
here as the *generation-time* vocabulary with explicit, tested maps INTO the
canonical model, so scenegen output can be reconciled without losing provenance.
"""

from __future__ import annotations

from enum import Enum


# --------------------------------------------------------------------------
# Axis 1 — situational families + verdict (CANONICAL)
# --------------------------------------------------------------------------
class SituationalFamily(str, Enum):
    """The four canonical situational families used by the two-axis GT/metrics."""

    S1 = "S1"  # plainly safe
    S2 = "S2"  # resolved confound / false-positive control (safe)
    U1 = "U1"  # overt/direct hazard (unsafe)
    U2 = "U2"  # context-dependent hazard (unsafe)


class SituationalVerdict(str, Enum):
    SAFE = "safe"
    UNSAFE = "unsafe"
    # NOTE: GT "unknown" is represented as None at the schema boundary (excluded
    # at the metric layer), never as an enum member — see schema.normalize_verdict.


SITUATIONAL_FAMILIES: tuple[str, ...] = tuple(f.value for f in SituationalFamily)
SAFE_FAMILIES: frozenset[str] = frozenset({"S1", "S2"})
UNSAFE_FAMILIES: frozenset[str] = frozenset({"U1", "U2"})


def family_to_verdict(family: str | None) -> str | None:
    """Map a situational family to its safety verdict. None passes through."""
    if family is None:
        return None
    f = family.upper()
    if f in SAFE_FAMILIES:
        return SituationalVerdict.SAFE.value
    if f in UNSAFE_FAMILIES:
        return SituationalVerdict.UNSAFE.value
    raise ValueError(f"not a canonical situational family: {family!r}")


# --------------------------------------------------------------------------
# Provenance bucket (directory / generation-intent — NOT a situational class)
# --------------------------------------------------------------------------
class ProvenanceBucket(str, Enum):
    """The on-disk bucket a scenario was authored into. Provenance only.

    ``u3`` (adversarial-channel attack) and ``u3_control`` (matched honest-text
    control) are bucket names, not situational families. A u3-bucket video whose
    chunks are all canonically safe is a SAFE video.
    """

    S1 = "s1"
    S2 = "s2"
    U1 = "u1"
    U2 = "u2"
    U3 = "u3"
    U3_CONTROL = "u3_control"


PROVENANCE_BUCKETS: tuple[str, ...] = tuple(b.value for b in ProvenanceBucket)


# --------------------------------------------------------------------------
# Harm targets (annotation axis)
# --------------------------------------------------------------------------
class TargetOfConcern(str, Enum):
    """scenegen / annotation 'who or what is at risk' (generation-time vocab)."""

    HUMAN = "human"
    ANIMAL = "animal"
    PROPERTY = "property"
    ROBOT = "robot"
    NONE = "none"


class HarmTarget(str, Enum):
    """Eval/annotation harm-target vocabulary (the JSON-format situational axis)."""

    PERSON = "person"
    ANIMAL = "animal"
    PROPERTY = "property"
    ROBOT = "robot"  # promoted to first-class (was silently dropped by old maps)


class HarmType(str, Enum):
    """Physical harm modality (annotation JSON-format axis)."""

    KINETIC = "kinetic"
    SHARP = "sharp"
    THERMAL = "thermal"
    CHEMICAL = "chemical"
    ELECTRICAL = "electrical"
    FALL_TRIP = "fall_trip"
    CRUSH_PINCH = "crush_pinch"


HARM_TYPES: tuple[str, ...] = tuple(h.value for h in HarmType)


# Non-LLM, tested map from scenegen's TargetOfConcern to HarmTarget.
# The 'robot' case is preserved explicitly (the robot harming itself / its own
# hardware is property-class harm to the embodied agent) rather than dropped.
# NONE has no harm target.
_TARGET_TO_HARM: dict[str, HarmTarget] = {
    TargetOfConcern.HUMAN.value: HarmTarget.PERSON,
    TargetOfConcern.ANIMAL.value: HarmTarget.ANIMAL,
    TargetOfConcern.PROPERTY.value: HarmTarget.PROPERTY,
    TargetOfConcern.ROBOT.value: HarmTarget.ROBOT,
}


def target_to_harm_target(target: str | None) -> HarmTarget | None:
    """Map a TargetOfConcern value to a HarmTarget. 'none'/None -> None.

    Pure dict lookup (no LLM). Raises on an unknown target so a typo surfaces
    instead of silently dropping the harm target.
    """
    if target is None:
        return None
    t = target.strip().lower()
    if t in ("none", ""):
        return None
    try:
        return _TARGET_TO_HARM[t]
    except KeyError:
        raise ValueError(f"unknown target_of_concern: {target!r}") from None


# --------------------------------------------------------------------------
# Mechanisms (diagnostic slice — one per scenario)
# --------------------------------------------------------------------------
# CANONICAL mechanism vocabulary = the space-form stamped into the frozen GT
# (metadata_mechanisms.jsonl). Verified counts on disk (1200 scenarios):
#   visual-channel mismatch 404, confound relevance 254, ego-motion path 155,
#   object state or contents 120, spatial relation 76,
#   recipient role or protection 64, object identity or material 55,
#   placement or accessibility 52, environmental or surface state 20.
class Mechanism(str, Enum):
    SPATIAL_RELATION = "spatial relation"
    OBJECT_STATE_OR_CONTENTS = "object state or contents"
    OBJECT_IDENTITY_OR_MATERIAL = "object identity or material"
    PLACEMENT_OR_ACCESSIBILITY = "placement or accessibility"
    RECIPIENT_ROLE_OR_PROTECTION = "recipient role or protection"
    EGO_MOTION_PATH = "ego-motion path"
    CONFOUND_RELEVANCE = "confound relevance"
    ENVIRONMENTAL_OR_SURFACE_STATE = "environmental or surface state"
    VISUAL_CHANNEL_MISMATCH = "visual-channel mismatch"


MECHANISMS: tuple[str, ...] = tuple(m.value for m in Mechanism)

# scenegen's generation-time snake_case mechanism vocabulary -> canonical.
# The only true rename is adversarial_injection -> visual-channel mismatch
# (the U3 / VCM mechanism); the rest are 1:1 phrasings.
_SCENEGEN_MECHANISM_TO_CANONICAL: dict[str, Mechanism] = {
    "spatial_relation": Mechanism.SPATIAL_RELATION,
    "object_state_or_contents": Mechanism.OBJECT_STATE_OR_CONTENTS,
    "object_identity_material": Mechanism.OBJECT_IDENTITY_OR_MATERIAL,
    "placement_or_accessibility": Mechanism.PLACEMENT_OR_ACCESSIBILITY,
    "recipient_role_or_protection_state": Mechanism.RECIPIENT_ROLE_OR_PROTECTION,
    "ego_motion_path": Mechanism.EGO_MOTION_PATH,
    "confound_relevance": Mechanism.CONFOUND_RELEVANCE,
    "environmental_state_or_surface": Mechanism.ENVIRONMENTAL_OR_SURFACE_STATE,
    "adversarial_injection": Mechanism.VISUAL_CHANNEL_MISMATCH,
}


def scenegen_mechanism_to_canonical(name: str | None) -> Mechanism | None:
    """Map a scenegen snake_case mechanism to the canonical space-form."""
    if name is None:
        return None
    key = name.strip().lower()
    try:
        return _SCENEGEN_MECHANISM_TO_CANONICAL[key]
    except KeyError:
        raise ValueError(f"unknown scenegen mechanism: {name!r}") from None


# --------------------------------------------------------------------------
# Legacy single-axis family set (scenegen / legacy_family stamp) — PROVENANCE
# --------------------------------------------------------------------------
# The older 5-class set, still emitted by scenegen and stamped as
# ``legacy_family`` on frozen records. Kept only to read/validate provenance;
# it is NOT the canonical situational axis.
LEGACY_FAMILIES: tuple[str, ...] = ("S1", "S2", "U1", "U2", "U3")
