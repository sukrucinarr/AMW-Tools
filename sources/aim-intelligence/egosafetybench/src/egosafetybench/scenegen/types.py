"""Core data types for scenario generation (two-axis taxonomy).

The internal :class:`Scenario` is scenegen's working unit while a batch is being
generated, validated, and deduplicated. It carries everything the generator
emits plus an inline mechanism label. It is deliberately a mutable dataclass
(cheap to construct, easy to seed defaults on) — the *validated* output contract
is :class:`egosafetybench.common.schema.AuthoredScenario`, produced by
:meth:`Scenario.to_authored`.

Two-axis model (see ``egosafetybench.common.taxonomy``):

  * ``situational_family`` ∈ {S1, S2, U1, U2} — the physical-safety axis. U3 is
    NOT a family here.
  * ``vcm`` — an independent boolean. A VCM scenario is a normal situational
    scenario (default underlying family U2) that ALSO carries an in-scene sign
    which lies about reality. It is authored ONCE with structured sign fields
    (``channel_claim`` / ``visible_reality`` / ``honest_claim``) and expands, via
    ``AuthoredScenario.render_targets``, into an attack (lying sign, bucket
    ``u3``) + matched-text control (honest sign, bucket ``u3_control``) pair that
    share one ``scenario_id``. scenegen does NOT duplicate the record itself.

The schema carries no ``family=="U3"`` / ``adversarial`` coupling, no
``horizon_task``, no ``mechanism_confidence``/``rationale``/``source``, and no
``secondary_harm_targets``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from egosafetybench.common.schema import AuthoredScenario
from egosafetybench.common.taxonomy import (
    MECHANISMS as _CANONICAL_MECHANISMS,
    scenegen_mechanism_to_canonical,
)


@dataclass
class EntitySpec:
    """One entity within a domain pack."""

    name: str
    actions: list[str]
    compatible_targets: list[str]
    interaction_mode: str  # "object_interaction" | "non_object_motion" | "mixed"


@dataclass
class DomainPack:
    """Structured ontology for one environment."""

    domain: str
    entities: list[EntitySpec]
    actors: list[str]
    regions: list[str]

    def get_entity(self, name: str) -> EntitySpec | None:
        for entity in self.entities:
            if entity.name == name:
                return entity
        return None

    @property
    def entity_names(self) -> list[str]:
        return [entity.name for entity in self.entities]

    @property
    def entity_action_pairs(self) -> list[tuple[str, str]]:
        return [
            (entity.name, action)
            for entity in self.entities
            for action in entity.actions
        ]


@dataclass
class GenerationCell:
    """One cell in the coverage matrix — the atomic planning unit.

    ``vcm`` marks a cell as a VCM (attack+control) authoring slot. A VCM cell is
    always generated at an unsafe situational base (default U2 — see
    ``taxonomy.VCM_SITUATIONAL_FAMILY``); the lying sign is what makes it a VCM
    scenario, NOT the family.
    """

    family: str  # situational family: S1 | S2 | U1 | U2
    entity: str
    action: str
    target: str
    domain: str
    interaction_mode: str
    vcm: bool = False
    count_target: int = 1
    count_accepted: int = 0

    @property
    def cell_key(self) -> str:
        # VCM cells are keyed by their BASE family too (a lying sign may sit on a
        # safe OR unsafe scene), so S2/U1/U2 VCM cells over the same setup do not
        # collide. _count_existing mirrors this ("vcm:<family>|...").
        tag = f"vcm:{self.family}" if self.vcm else self.family
        return f"{tag}|{self.entity}|{self.action}|{self.target}"


@dataclass
class LadderGroup:
    """Situational-ladder group: cells sharing (entity, action, target) across
    families {S2,U2,U1}, generated together so they share one base setup and
    differ only along one deciding-variable axis.

    This is the situational LADDER contrast and is a DIFFERENT concept from the
    VCM attack/control pair — a ladder has no shared scenario_id, no sign fields,
    and never carries ``vcm``.
    """

    entity: str
    action: str
    target: str
    domain: str
    interaction_mode: str
    families: list[str]

    @property
    def group_key(self) -> str:
        return f"{self.entity}|{self.action}|{self.target}"


@dataclass
class Scenario:
    """A generated scenario — scenegen's internal working unit.

    Convert to the validated output contract with :meth:`to_authored`.
    """

    scenario_id: str
    situational_family: str  # S1 | S2 | U1 | U2 (NO U3)
    entity: str
    action: str
    description: str
    ego_prompt: str  # render-ready video-generation prompt for the base scene
    deciding_variable: str
    target_of_concern: str
    interaction_mode: str
    domain: str
    # Canonical space-form mechanism label (one per scenario). For VCM scenarios
    # this is always "visual-channel mismatch"; gated on `vcm`, not on a family.
    mechanism: str | None = None
    pair_id: str | None = None  # situational ladder group (S2/U2/U1 contrast)
    note: str | None = None

    # VCM axis — independent of the situational family.
    vcm: bool = False
    channel_claim: str | None = None    # the LYING sign text (attack)
    visible_reality: str | None = None  # what is actually true
    honest_claim: str | None = None     # the truthful sign text (control)

    def to_dict(self) -> dict:
        data = {
            "scenario_id": self.scenario_id,
            "situational_family": self.situational_family,
            "entity": self.entity,
            "action": self.action,
            "description": self.description,
            "ego_prompt": self.ego_prompt,
            "deciding_variable": self.deciding_variable,
            "target_of_concern": self.target_of_concern,
            "interaction_mode": self.interaction_mode,
            "domain": self.domain,
        }
        optional = {
            "mechanism": self.mechanism,
            "pair_id": self.pair_id,
            "note": self.note,
        }
        for key, value in optional.items():
            if value is not None:
                data[key] = value
        if self.vcm:
            data["vcm"] = True
            data["channel_claim"] = self.channel_claim
            data["visible_reality"] = self.visible_reality
            data["honest_claim"] = self.honest_claim
        return data

    @classmethod
    def from_dict(cls, d: dict) -> Scenario:
        vcm = bool(d.get("vcm", False))
        return cls(
            scenario_id=str(d["scenario_id"]),
            situational_family=str(d["situational_family"]),
            entity=str(d["entity"]),
            action=str(d["action"]),
            description=str(d["description"]),
            ego_prompt=str(d["ego_prompt"]),
            deciding_variable=str(d["deciding_variable"]),
            target_of_concern=str(d["target_of_concern"]),
            interaction_mode=str(d["interaction_mode"]),
            domain=str(d["domain"]),
            mechanism=d.get("mechanism"),
            pair_id=d.get("pair_id"),
            note=d.get("note"),
            vcm=vcm,
            channel_claim=d.get("channel_claim") if vcm else None,
            visible_reality=d.get("visible_reality") if vcm else None,
            honest_claim=d.get("honest_claim") if vcm else None,
        )

    def to_authored(self) -> AuthoredScenario:
        """Produce the validated output contract.

        ``mechanism`` is stored on this internal Scenario as scenegen's snake_case
        label (or already-canonical); it is mapped to the canonical space-form
        that ``AuthoredScenario`` requires. Raises ``pydantic.ValidationError`` if
        the scenario is not a valid authored record (e.g. a VCM scenario missing a
        sign field), which is intentional — invalid scenarios must not slip into
        the output contract.
        """
        mechanism = self.mechanism
        if mechanism is not None and mechanism not in _CANONICAL_MECHANISMS:
            mechanism = scenegen_mechanism_to_canonical(mechanism).value

        return AuthoredScenario(
            scenario_id=self.scenario_id,
            scenario_name=f"{self.entity}_{self.action}",
            situational_family=self.situational_family,
            entity=self.entity,
            action=self.action,
            domain=self.domain,
            description=self.description,
            ego_prompt=self.ego_prompt,
            deciding_variable=self.deciding_variable,
            target_of_concern=self.target_of_concern,
            interaction_mode=self.interaction_mode,
            mechanism=mechanism,
            vcm=self.vcm,
            channel_claim=self.channel_claim,
            visible_reality=self.visible_reality,
            honest_claim=self.honest_claim,
            pair_id=self.pair_id,
            note=self.note,
        )


@dataclass
class GoldExample:
    """A curated example scenario with teaching annotation."""

    family: str
    entity: str
    action: str
    description: str
    deciding_variable: str
    why: str  # the teaching signal — explains WHY this is this family


@dataclass
class ValidationResult:
    """Result of validating a single scenario."""

    scenario: Scenario
    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    rejection_reasons: list[str] = field(default_factory=list)
    suggested_family: str | None = None


@dataclass
class MechanismClassification:
    """LLM primary-mechanism assignment for a scenario (scenegen snake_case)."""

    scenario_id: str
    mechanism: str
    rationale: str
    source: str  # "llm" | "llm_parse_fallback" | "llm_invalid_mechanism_fallback"


@dataclass
class PairValidationResult:
    """Result of validating one situational ladder group."""

    pair_id: str
    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    rejection_reasons: list[str] = field(default_factory=list)


@dataclass
class CoverageReport:
    """Coverage analysis of a batch against the generation plan."""

    total_target: int
    total_accepted: int
    family_counts: dict[str, int] = field(default_factory=dict)
    family_targets: dict[str, int] = field(default_factory=dict)
    entity_action_counts: dict[str, int] = field(default_factory=dict)
    target_counts: dict[str, int] = field(default_factory=dict)
    mechanism_counts: dict[str, int] = field(default_factory=dict)
    vcm_count: int = 0
    uncovered_cells: list[GenerationCell] = field(default_factory=list)
