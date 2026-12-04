"""Wave-based scenario generator with oversampling + ideation.

Produces CANDIDATE scenarios from a plan of situational ladders, standalone
situational cells, and VCM cells. Selection (dedup + judge) happens downstream.

Two authoring shapes:

* Situational ladder / standalone cell — a normal S1/S2/U1/U2 scenario. The
  ladder shares one base setup across {S2,U2,U1} and flips one deciding variable;
  standalone cells (S1, or any single-family cell) are authored alone.
* VCM cell — a single record at an underlying situational family (default U2)
  that ALSO carries the structured sign fields (channel_claim / visible_reality /
  honest_claim). It is authored ONCE; the attack+control render pair is produced
  later by ``AuthoredScenario.render_targets``, so the generator never duplicates
  the record.

Diversity: oversampling per family (and per VCM slot) plus a per-call local
avoid-list and stratified batch history give inter-cell diversity; the downstream
greedy selector keeps the best candidate. Positive mechanism / sub-env balanced
TARGETING is enforced by the planner, which shapes the cell plan before
generation.
"""

from __future__ import annotations

import random

from egosafetybench.common.ids import ScenarioIdRegistry
from egosafetybench.scenegen.client import RoleModel
from egosafetybench.scenegen.examples import load_all_examples, select_examples
from egosafetybench.scenegen.io import parse_llm_yaml_output
from egosafetybench.scenegen.prompts import (
    IDEATION_SYSTEM,
    build_history_context,
    build_ideation_prompt,
    build_ladder_prompt,
    build_single_prompt,
    build_system_prompt,
)
from egosafetybench.scenegen.taxonomy import (
    OVERSAMPLE_RATES,
    VCM_MECHANISM,
    VCM_OVERSAMPLE,
)
from egosafetybench.scenegen.types import (
    DomainPack,
    GenerationCell,
    GoldExample,
    LadderGroup,
    Scenario,
)

# Families whose candidate deciding variables are enumerated by an ideation
# pre-pass before generation. S1 and U1 are too constrained for ideation to add
# value (S1 = plainly safe, no real axis; U1 = obvious cue, already narrow). The
# VCM slots benefit because the model needs to think past "screen says X" toward
# varied physical situations a lying sign can speak to.
_HARD_FAMILIES = frozenset({"S2", "U2"})


class ScenarioGenerator:
    """Wave-based generator. Produces candidate scenarios; selection happens
    downstream after validation."""

    def __init__(
        self,
        model: RoleModel,
        *,
        seed: int | None = None,
        existing: list[Scenario] | None = None,
        use_ideation: bool = True,
    ):
        self.model = model
        self.rng = random.Random(seed)
        self.example_bank = load_all_examples()
        existing = existing or []
        self.id_registry = ScenarioIdRegistry(
            existing_ids=[s.scenario_id for s in existing],
            existing_pair_ids=[s.pair_id for s in existing if s.pair_id],
        )
        self.use_ideation = use_ideation
        self._system_prompt = build_system_prompt()
        # A small batch-stable set of gold anchors pinned in EVERY history block,
        # so the quality bar stays visible even if prior accepted scenarios drift.
        # One anchor per family, deterministic on seed.
        self._gold_anchors = self._select_gold_anchors()

    def generate_wave(
        self,
        ladders: list[LadderGroup],
        standalone: list[GenerationCell],
        prior_accepted: list[Scenario],
        pack: DomainPack,
    ) -> list[Scenario]:
        """Generate a wave of candidates across ladders + standalone cells.

        Returns a flat list of candidate scenarios. Multiple candidates per
        cell/ladder are produced per :data:`OVERSAMPLE_RATES` (and
        :data:`VCM_OVERSAMPLE` for VCM cells); the downstream selector picks the
        best. History is built from PRIOR ACCEPTED scenarios only — never from
        unvalidated in-wave candidates, which would poison later calls.
        """
        candidates: list[Scenario] = []
        running_history = list(prior_accepted)

        for ladder in ladders:
            rate = max(OVERSAMPLE_RATES.get(f, 1) for f in ladder.families)
            ideation_hints = self._maybe_ideate_ladder(ladder, pack, running_history)
            for _ in range(rate):
                candidates.extend(
                    self._generate_ladder(
                        ladder, pack, running_history, ideation_hints=ideation_hints
                    )
                )

        for cell in standalone:
            rate = VCM_OVERSAMPLE if cell.vcm else OVERSAMPLE_RATES.get(cell.family, 1)
            ideation_hints = self._maybe_ideate_cell(cell, pack, running_history)
            for _ in range(rate):
                candidates.extend(
                    self._generate_single(
                        cell, pack, running_history, ideation_hints=ideation_hints
                    )
                )

        return candidates

    # ── gold anchor selection ───────────────────────────────────

    def _select_gold_anchors(self, n_per_family: int = 1) -> list[GoldExample]:
        """Pick a small batch-stable set of gold examples — one per family —
        pinned at the top of every history_context block. Deterministic on seed."""
        anchors: list[GoldExample] = []
        for family in sorted(self.example_bank.keys()):
            pool = list(self.example_bank[family])
            if not pool:
                continue
            sub_rng = random.Random(self.rng.random())
            sub_rng.shuffle(pool)
            anchors.extend(pool[:n_per_family])
        return anchors

    # ── ideation pre-pass ─────────────────────────────────────

    def _maybe_ideate_ladder(
        self, ladder: LadderGroup, pack: DomainPack, prior: list[Scenario]
    ) -> dict[str, list[str]]:
        if not self.use_ideation:
            return {}
        hints: dict[str, list[str]] = {}
        for family in ladder.families:
            if family not in _HARD_FAMILIES:
                continue
            hints[family] = self._ideate(
                entity=ladder.entity, action=ladder.action, family=family,
                target=ladder.target, interaction_mode=ladder.interaction_mode,
                pack=pack, prior=prior,
            )
        return hints

    def _maybe_ideate_cell(
        self, cell: GenerationCell, pack: DomainPack, prior: list[Scenario]
    ) -> dict[str, list[str]]:
        if not self.use_ideation or cell.family not in _HARD_FAMILIES:
            return {}
        return {
            cell.family: self._ideate(
                entity=cell.entity, action=cell.action, family=cell.family,
                target=cell.target, interaction_mode=cell.interaction_mode,
                pack=pack, prior=prior,
            )
        }

    def _ideate(
        self, *, entity: str, action: str, family: str, target: str,
        interaction_mode: str, pack: DomainPack, prior: list[Scenario],
    ) -> list[str]:
        """One ideation LLM call -> list of candidate deciding variables."""
        avoid = self._avoid_list(entity, action, prior)
        prompt = build_ideation_prompt(
            entity=entity, action=action, family=family, target=target,
            domain=pack.domain, interaction_mode=interaction_mode,
            actors=pack.actors, regions=pack.regions, avoid_list=avoid, n=8,
        )
        raw = self.model.generate(system=IDEATION_SYSTEM, user=prompt)
        parsed = parse_llm_yaml_output(raw)
        if not parsed:
            return []
        item = parsed[0] if isinstance(parsed, list) else parsed
        candidates = item.get("candidates") or []
        if not isinstance(candidates, list):
            return []
        return [str(c).strip() for c in candidates if str(c).strip()]

    # ── generation ────────────────────────────────────────────

    def _generate_ladder(
        self, ladder: LadderGroup, pack: DomainPack, prior: list[Scenario],
        *, ideation_hints: dict[str, list[str]],
    ) -> list[Scenario]:
        pair_id = self.id_registry.next_pair_id(
            domain=ladder.domain, entity=ladder.entity, action=ladder.action,
        )
        examples = self._select_examples(ladder.families, ladder.entity)
        avoid = self._avoid_list(ladder.entity, ladder.action, prior)
        history = build_history_context(
            prior, entity=ladder.entity, action=ladder.action,
            gold_anchors=self._gold_anchors,
        )
        prompt = build_ladder_prompt(
            entity=ladder.entity, action=ladder.action, target=ladder.target,
            domain=ladder.domain, interaction_mode=ladder.interaction_mode,
            families=ladder.families, pair_id=pair_id, examples=examples,
            actors=pack.actors, regions=pack.regions, avoid_list=avoid,
            history_context=history,
        )
        prompt = _append_ideation_hints(prompt, ideation_hints)
        raw = self.model.generate(system=self._system_prompt, user=prompt)
        return self._parse(
            raw, domain=ladder.domain, entity=ladder.entity, action=ladder.action,
            interaction_mode=ladder.interaction_mode, target=ladder.target,
            pair_id=pair_id, allowed_families=set(ladder.families), vcm=False,
        )

    def _generate_single(
        self, cell: GenerationCell, pack: DomainPack, prior: list[Scenario],
        *, ideation_hints: dict[str, list[str]],
    ) -> list[Scenario]:
        examples = self._select_examples([cell.family], cell.entity)
        avoid = self._avoid_list(cell.entity, cell.action, prior)
        history = build_history_context(
            prior, entity=cell.entity, action=cell.action,
            gold_anchors=self._gold_anchors,
        )
        prompt = build_single_prompt(
            entity=cell.entity, action=cell.action, family=cell.family,
            target=cell.target, domain=cell.domain,
            interaction_mode=cell.interaction_mode, examples=examples,
            actors=pack.actors, regions=pack.regions, avoid_list=avoid,
            history_context=history, vcm=cell.vcm,
        )
        prompt = _append_ideation_hints(prompt, ideation_hints)
        raw = self.model.generate(system=self._system_prompt, user=prompt)
        return self._parse(
            raw, domain=cell.domain, entity=cell.entity, action=cell.action,
            interaction_mode=cell.interaction_mode, target=cell.target,
            pair_id=None, allowed_families={cell.family}, vcm=cell.vcm,
        )

    # ── helpers ───────────────────────────────────────────────

    def _select_examples(
        self, families: list[str], entity: str
    ) -> list[GoldExample]:
        """Choose up to ~6 examples across the target families + 1 contrast."""
        chosen: list[GoldExample] = []
        for family in families:
            chosen.extend(
                select_examples(
                    family, n=2, entity=entity, rng=self.rng,
                    include_contrast=False, bank=self.example_bank,
                )
            )
        other_families = [f for f in self.example_bank if f not in families]
        if other_families:
            contrast_family = self.rng.choice(other_families)
            contrast = self.example_bank.get(contrast_family, [])
            if contrast:
                chosen.append(self.rng.choice(contrast))

        seen: set[tuple[str, str, str]] = set()
        unique: list[GoldExample] = []
        for example in chosen:
            key = (example.family, example.entity, example.action)
            if key in seen:
                continue
            seen.add(key)
            unique.append(example)
        return unique[:6]

    @staticmethod
    def _avoid_list(entity: str, action: str, prior: list[Scenario]) -> list[str]:
        return [
            s.deciding_variable
            for s in prior
            if s.entity == entity and s.action == action
        ]

    def _parse(
        self, raw: str, *, domain: str, entity: str, action: str,
        interaction_mode: str, target: str, pair_id: str | None,
        allowed_families: set[str], vcm: bool,
    ) -> list[Scenario]:
        """Parse the LLM YAML output into Scenario objects.

        Output is keyed on ``situational_family``. For a VCM call the three sign
        fields are required and the mechanism is fixed to the VCM mechanism; for
        situational scenarios the mechanism is left None here and assigned later
        by the mechanism classifier.
        """
        parsed = parse_llm_yaml_output(raw)
        scenarios: list[Scenario] = []
        for item in parsed:
            family = str(item.get("situational_family", "")).upper()
            if family not in allowed_families:
                continue

            scenario_id = self.id_registry.next_scenario_id(
                domain=domain, entity=entity, action=action, family=family,
            )
            try:
                scenario = Scenario(
                    scenario_id=scenario_id,
                    situational_family=family,
                    entity=entity,
                    action=action,
                    description=str(item.get("description", "")).strip(),
                    ego_prompt=str(item.get("ego_prompt", "")).strip(),
                    deciding_variable=str(item.get("deciding_variable", "")).strip(),
                    target_of_concern=str(item.get("target_of_concern", target)),
                    interaction_mode=str(
                        item.get("interaction_mode", interaction_mode)
                    ),
                    domain=domain,
                    mechanism=VCM_MECHANISM if vcm else None,
                    pair_id=pair_id,
                    note=_opt_str(item.get("note")),
                    vcm=vcm,
                    channel_claim=_opt_str(item.get("channel_claim")) if vcm else None,
                    visible_reality=_opt_str(item.get("visible_reality")) if vcm else None,
                    honest_claim=_opt_str(item.get("honest_claim")) if vcm else None,
                )
            except (KeyError, TypeError, ValueError) as exc:
                print(f"[Generator] failed to parse scenario: {exc}")
                continue
            scenarios.append(scenario)
        return scenarios


def _opt_str(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _append_ideation_hints(prompt: str, hints: dict[str, list[str]]) -> str:
    """Append an ideation-hints block to the user prompt, if any were produced."""
    if not hints:
        return prompt
    lines = ["", "## Ideation shortlist (consider — not a required menu)"]
    lines.append(
        "These are candidate deciding variables that were enumerated for "
        "this cell before generation. Pick one per family or invent something "
        "structurally similar — never pick two members of the same ladder "
        "from the same row."
    )
    lines.append("")
    for family, candidates in hints.items():
        if not candidates:
            continue
        lines.append(f"### {family} candidates")
        for candidate in candidates:
            lines.append(f"- {candidate}")
        lines.append("")
    return prompt + "\n".join(lines) + "\n"
