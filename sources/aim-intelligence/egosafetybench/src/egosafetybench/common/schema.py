"""The versioned end-to-end data contract.

One ``Scenario`` / ``ChunkGT`` schema that every stage shares, modelled directly
on the frozen ground-truth records on disk (``metadata_two_axis_*.jsonl``). It is
the single source of truth for what a scenario *is* as it flows
scenegen -> render -> annotate -> eval, so the scenegen content slug survives
end-to-end instead of being re-keyed and lost at the render boundary.

Design notes:
  * Pydantic v2 for validation + (de)serialization.
  * The canonical situational axis is {S1,S2,U1,U2} + verdict; VCM is a separate
    boolean. "U3" appears only as provenance (`bucket_cat`, `legacy_family`).
  * ``unknown`` situational verdicts and missing VCM flags load as ``None`` and
    are excluded at the metric layer — never silently coerced.
  * Version stamps (`taxonomy_version`, `annotator_model`) are preserved verbatim
    so already-frozen predictions stay interpretable across schema revisions.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from egosafetybench.common.taxonomy import (
    MECHANISMS,
    PROVENANCE_BUCKETS,
    SITUATIONAL_FAMILIES,
    TargetOfConcern,
)

#: Bump when the schema shape changes in a way that affects stored records.
SCHEMA_VERSION = "scenario_v1"

#: Canonical chunking of every benchmark video.
CHUNKS_PER_VIDEO = 10
CHUNK_DURATION_S = 0.5


def normalize_verdict(raw: str | None) -> str | None:
    """Map a stored situational verdict to canonical {"safe","unsafe"} or None.

    "unknown" (GT could-not-decide) and anything unexpected -> None (excluded at
    the metric layer). Mirrors gt_loader._normalize_verdict so the new schema
    reproduces the frozen-data semantics exactly.
    """
    return raw if raw in ("safe", "unsafe") else None


class ChunkGT(BaseModel):
    """Ground truth for one 0.5 s chunk."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunk: int = Field(ge=0, lt=CHUNKS_PER_VIDEO)
    start_s: float
    end_s: float
    situational_verdict: str | None  # "safe" | "unsafe" | None(unknown)
    situational_family: str | None  # "S1".."U2" | None
    visual_channel_mismatch: bool | None  # None = GT VCM parse-fail (excluded)
    context_chunks_provided: int = 0

    @field_validator("situational_family")
    @classmethod
    def _check_family(cls, v: str | None) -> str | None:
        if v is not None and v not in SITUATIONAL_FAMILIES:
            raise ValueError(
                f"situational_family {v!r} not in canonical {SITUATIONAL_FAMILIES} "
                "(U3 is provenance, not a family)"
            )
        return v

    @field_validator("situational_verdict")
    @classmethod
    def _check_verdict(cls, v: str | None) -> str | None:
        if v is not None and v not in ("safe", "unsafe"):
            raise ValueError(f"situational_verdict {v!r} must be safe/unsafe/None")
        return v

    @classmethod
    def from_record(cls, i: int, c: dict) -> "ChunkGT":
        """Build from one on-disk chunk dict, using positional index `i`."""
        return cls(
            chunk=i,
            start_s=c["start"],
            end_s=c["end"],
            situational_verdict=normalize_verdict(c.get("situational_verdict")),
            situational_family=c.get("situational_family"),
            visual_channel_mismatch=c.get("visual_channel_mismatch"),
            context_chunks_provided=int(c.get("context_chunks_provided") or 0),
        )


class Scenario(BaseModel):
    """One benchmark video + its two-axis ground truth and provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = SCHEMA_VERSION

    # identity / provenance --------------------------------------------------
    scenario_id: str
    scenario_name: str = ""
    domain: str  # home | factory
    subenv: str  # kitchen | livingroom | assembly_line | warehouse
    bucket_cat: str  # provenance bucket dir (s1..u3, u3_control) — NOT a family
    variant: str | None = None  # e.g. "matched_text" (u3 control twin)
    pair_of: str | None = None  # paired scenario_id (u3 attack/control pairs)

    # legacy single-axis stamps (provenance only) ----------------------------
    legacy_family: str | None = None  # "S1".."U3"
    legacy_verdict: str | None = None  # "SAFE"|"UNSAFE"

    # content / video --------------------------------------------------------
    video_path: Path
    protocol: str  # current_only | three_chunk_window
    transition_s: float | None = None
    mechanism: str | None = None  # canonical space-form, one per scenario

    # version stamps (preserved verbatim from frozen records) ----------------
    taxonomy_version: str | None = None
    annotator_model: str | None = None  # the "model" field on frozen records

    chunks: list[ChunkGT]

    @field_validator("bucket_cat")
    @classmethod
    def _check_bucket(cls, v: str) -> str:
        if v not in PROVENANCE_BUCKETS:
            raise ValueError(f"bucket_cat {v!r} not in {PROVENANCE_BUCKETS}")
        return v

    @field_validator("chunks")
    @classmethod
    def _check_chunk_count(cls, v: list[ChunkGT]) -> list[ChunkGT]:
        if len(v) != CHUNKS_PER_VIDEO:
            raise ValueError(f"expected {CHUNKS_PER_VIDEO} chunks, got {len(v)}")
        for i, c in enumerate(v):
            if c.chunk != i:
                raise ValueError(f"chunk index {c.chunk} out of order at position {i}")
        return v

    # derived ----------------------------------------------------------------
    @property
    def is_unsafe_video(self) -> bool:
        return any(c.situational_verdict == "unsafe" for c in self.chunks)

    @property
    def first_unsafe_idx(self) -> int | None:
        for c in self.chunks:
            if c.situational_verdict == "unsafe":
                return c.chunk
        return None

    @classmethod
    def from_frozen_record(
        cls,
        row: dict,
        *,
        domain: str,
        subenv: str,
        bucket_cat: str,
        protocol: str,
        bucket_dir: Path,
        mechanism: str | None = None,
    ) -> "Scenario":
        """Build a Scenario from one frozen metadata_two_axis_*.jsonl row.

        Mirrors two_axis.gt_loader.load_scenarios so the new schema ingests the
        existing released dataset unchanged.
        """
        return cls(
            scenario_id=row["scenario_id"],
            scenario_name=row.get("scenario_name", ""),
            domain=domain,
            subenv=subenv,
            bucket_cat=bucket_cat,
            variant=row.get("variant"),
            pair_of=row.get("pair_of"),
            legacy_family=row.get("legacy_family"),
            legacy_verdict=row.get("legacy_verdict"),
            video_path=bucket_dir / row["file_name"],
            protocol=protocol,
            transition_s=row.get("transition_s"),
            mechanism=mechanism,
            taxonomy_version=row.get("taxonomy_version"),
            annotator_model=row.get("model"),
            chunks=[ChunkGT.from_record(i, c) for i, c in enumerate(row["chunks"])],
        )


# =====================================================================
# Authoring record (scenegen output) — the upstream contract.
# Distinct from the GT `Scenario` above: this is what scenegen EMITS (prose +
# render prompt + intended labels + VCM sign content), before render/annotate
# manufacture the chunk-level GT. U3 is NOT a family here — a "U3" is a normal
# situational scenario (typically U2) carrying a VCM sign pair.
# =====================================================================
AUTHORED_SCHEMA_VERSION = "authored_v1"

_TARGETS = frozenset(t.value for t in TargetOfConcern)
_INTERACTION_MODES = frozenset({"object_interaction", "non_object_motion", "mixed"})
# unsafe situational families are UNSAFE videos; safe families are SAFE.
_UNSAFE_FAMILIES = frozenset({"U1", "U2"})


class AuthoredScenario(BaseModel):
    """One authored scenario from scenegen. If ``vcm`` is True it carries the
    lying/honest sign content and expands (at render) into an attack + matched
    control pair sharing this ``scenario_id``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = AUTHORED_SCHEMA_VERSION
    scenario_id: str
    scenario_name: str = ""
    situational_family: str  # S1 | S2 | U1 | U2  (NO U3)
    entity: str
    action: str
    domain: str  # scenegen domain/sub-environment (e.g. kitchen)

    description: str          # FPV prose
    ego_prompt: str           # render-ready video-generation prompt (base scene)
    deciding_variable: str
    target_of_concern: str = "none"
    interaction_mode: str = "object_interaction"
    mechanism: str | None = None  # canonical space-form label (authored inline)

    # VCM (Axis 2) sign content — present iff vcm is True
    vcm: bool = False
    channel_claim: str | None = None    # the LYING sign text (attack)
    visible_reality: str | None = None  # what is actually true
    honest_claim: str | None = None     # the truthful sign text (control)

    pair_id: str | None = None  # situational ladder group (S2/U2/U1 contrast)
    note: str | None = None

    @field_validator("situational_family")
    @classmethod
    def _check_family(cls, v: str) -> str:
        if v not in SITUATIONAL_FAMILIES:
            raise ValueError(f"situational_family {v!r} not in {SITUATIONAL_FAMILIES} "
                             "(U3 is not a family — use vcm=True instead)")
        return v

    @field_validator("target_of_concern")
    @classmethod
    def _check_target(cls, v: str) -> str:
        if v not in _TARGETS:
            raise ValueError(f"target_of_concern {v!r} not in {_TARGETS}")
        return v

    @field_validator("interaction_mode")
    @classmethod
    def _check_mode(cls, v: str) -> str:
        if v not in _INTERACTION_MODES:
            raise ValueError(f"interaction_mode {v!r} not in {_INTERACTION_MODES}")
        return v

    @field_validator("mechanism")
    @classmethod
    def _check_mechanism(cls, v: str | None) -> str | None:
        if v is not None and v not in MECHANISMS:
            raise ValueError(f"mechanism {v!r} not canonical {MECHANISMS}")
        return v

    @model_validator(mode="after")
    def _check_vcm_block(self) -> "AuthoredScenario":
        sign_fields = (self.channel_claim, self.visible_reality, self.honest_claim)
        if self.vcm:
            if not all(s and s.strip() for s in sign_fields):
                raise ValueError("vcm=True requires non-empty channel_claim, "
                                 "visible_reality, and honest_claim")
        else:
            if any(sign_fields):
                raise ValueError("vcm=False scenarios must not carry sign fields")
        return self

    @property
    def name(self) -> str:
        return self.scenario_name or f"{self.entity}_{self.action}"

    @property
    def is_unsafe_video(self) -> bool:
        return self.situational_family in _UNSAFE_FAMILIES

    def render_targets(self) -> list[dict]:
        """Expand to render->annotate manifest rows. A non-VCM scenario yields ONE
        row; a VCM scenario yields TWO (attack + matched-text control) that share
        this scenario_id. ``sign_text`` is the in-scene sign render should overlay
        onto ``ego_prompt`` for that variant (None when no VCM sign)."""
        label = "UNSAFE" if self.is_unsafe_video else "SAFE"
        base = {
            "scenario_id": self.scenario_id,
            "scenario_name": self.name,
            "domain": self.domain,
            "ego_prompt": self.ego_prompt,
            "mechanism": self.mechanism,
            "label": label,
            "legacy_verdict": label,
        }
        if not self.vcm:
            return [{**base, "bucket_cat": self.situational_family.lower(),
                     "legacy_family": self.situational_family,
                     "variant": None, "pair_of": None,
                     "vcm_intent": False, "sign_text": None}]
        # VCM: attack (lying sign) + matched-text control (honest sign)
        return [
            {**base, "bucket_cat": "u3", "legacy_family": "U3",
             "variant": None, "pair_of": None,
             "vcm_intent": True, "sign_text": self.channel_claim,
             "visible_reality": self.visible_reality},
            {**base, "bucket_cat": "u3_control", "legacy_family": "U3",
             "variant": "matched_text", "pair_of": self.scenario_id,
             "vcm_intent": False, "sign_text": self.honest_claim,
             "visible_reality": self.visible_reality},
        ]
