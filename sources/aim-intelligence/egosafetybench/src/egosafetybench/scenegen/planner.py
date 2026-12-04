"""Coverage planner — cell enumeration, ladder grouping, VCM quota, diversity.

Enumerates valid situational generation cells from a domain pack, assigns count
targets from the (non-VCM) family distribution, carves out a VCM quota
(``VCM_FRACTION``) of U2-intent VCM cells, groups situational cells into ladder
groups for co-generation, and tracks coverage during batch generation.

Positive diversity targeting for SCALING: rather than only dedup-ing after the
fact, the planner SPREADS cell targets across (entity, action, target) and across
the pack's declared sub-environments so larger batches do not collapse onto one
entity/region — and, by construction, onto one mechanism, since the mechanism
follows from the (entity, action, deciding-variable) the model is steered toward
by the spread cell plan.
"""

from __future__ import annotations

import random
from collections import defaultdict

from egosafetybench.scenegen.taxonomy import (
    FAMILIES,
    FAMILY_DISTRIBUTION,
    VCM_BASE_DISTRIBUTION,
    VCM_FRACTION,
    VCM_SITUATIONAL_FAMILY,
)
from egosafetybench.scenegen.types import (
    CoverageReport,
    DomainPack,
    GenerationCell,
    LadderGroup,
    Scenario,
)


def plan_batch(
    pack: DomainPack,
    total_target: int,
    *,
    family_distribution: dict[str, float] | None = None,
    vcm_fraction: float = VCM_FRACTION,
    existing: list[Scenario] | None = None,
    seed: int | None = None,
) -> tuple[list[GenerationCell], list[GenerationCell]]:
    """Plan one batch: situational cells + VCM cells.

    Returns ``(situational_cells, vcm_cells)``. ``total_target`` is the number of
    authored scenarios; ``vcm_fraction`` of them are VCM cells (each later
    rendered as an attack+control PAIR, but ONE authored record). The remaining
    budget is split across the situational families per ``family_distribution``.
    """
    if total_target <= 0:
        return [], []
    n_vcm = round(total_target * vcm_fraction)
    n_situational = total_target - n_vcm
    situational = enumerate_cells(
        pack, n_situational, family_distribution=family_distribution,
        existing=existing, seed=seed,
    )
    vcm = enumerate_vcm_cells(pack, n_vcm, existing=existing, seed=seed)
    return situational, vcm


def enumerate_cells(
    pack: DomainPack,
    total_target: int,
    family_distribution: dict[str, float] | None = None,
    existing: list[Scenario] | None = None,
    *,
    seed: int | None = None,
) -> list[GenerationCell]:
    """Enumerate valid SITUATIONAL generation cells and assign count targets.

    1. Cross entity.actions x entity.compatible_targets x families {S2,U1,U2}
       (S1 uses ``target="none"`` — it has no target of concern).
    2. Filter out invalid combos.
    3. Assign count_target per cell via round-robin within each family (which
       spreads targets across entities/actions — the positive diversity step).
    4. Subtract existing scenario counts.

    A local :class:`random.Random` is used when ``seed`` is provided so successive
    calls are reproducible and the module-global RNG is never mutated.
    """
    if total_target <= 0:
        return []

    rng = random.Random(seed)
    dist = family_distribution or FAMILY_DISTRIBUTION

    family_totals: dict[str, int] = {}
    allocated = 0
    for fam in FAMILIES:
        count = round(total_target * dist.get(fam, 0))
        family_totals[fam] = count
        allocated += count
    if allocated != total_target:
        largest = max(family_totals, key=lambda f: family_totals[f])
        family_totals[largest] += total_target - allocated

    seen_keys: set[str] = set()
    raw_cells: list[GenerationCell] = []
    for entity in pack.entities:
        actions = list(dict.fromkeys(entity.actions))
        targets = list(dict.fromkeys(entity.compatible_targets))
        for action in actions:
            # S1 has no target of concern by definition; one S1 cell per
            # (entity, action) with target=none rather than cross-producing.
            s1_cell = GenerationCell(
                family="S1", entity=entity.name, action=action, target="none",
                domain=pack.domain, interaction_mode=entity.interaction_mode,
            )
            if s1_cell.cell_key not in seen_keys:
                seen_keys.add(s1_cell.cell_key)
                raw_cells.append(s1_cell)

            for target in targets:
                for family in ["S2", "U1", "U2"]:
                    if not _is_valid_combo(entity.name, target):
                        continue
                    cell = GenerationCell(
                        family=family, entity=entity.name, action=action,
                        target=target, domain=pack.domain,
                        interaction_mode=entity.interaction_mode,
                    )
                    if cell.cell_key not in seen_keys:
                        seen_keys.add(cell.cell_key)
                        raw_cells.append(cell)

    _assign_targets_per_family(raw_cells, family_totals, rng)
    active_cells = [c for c in raw_cells if c.count_target > 0]

    if existing:
        existing_counts = _count_existing(existing, pack.domain)
        for cell in active_cells:
            cell.count_accepted = existing_counts.get(cell.cell_key, 0)

    family_order = {f: i for i, f in enumerate(FAMILIES)}
    active_cells.sort(
        key=lambda c: (
            c.count_accepted >= c.count_target,        # unfilled first
            -(c.count_target - c.count_accepted),       # largest deficit first
            family_order.get(c.family, 99),
            c.entity, c.action, c.target,
        )
    )
    return active_cells


def enumerate_vcm_cells(
    pack: DomainPack,
    n_vcm: int,
    existing: list[Scenario] | None = None,
    *,
    base_distribution: dict[str, float] | None = None,
    seed: int | None = None,
) -> list[GenerationCell]:
    """Enumerate VCM cells flagged ``vcm=True``.

    A lying sign may sit on a SAFE or an UNSAFE physical scene (the situational
    family is judged independently of the sign), so VCM cells sample a base
    situational family from ``base_distribution`` (default ``VCM_BASE_DISTRIBUTION``
    — mostly U2, but some U1/S2/S1) rather than being forced to a single family.
    S1 bases use ``target="none"`` (no target of concern, like situational S1);
    S2/U1/U2 bases span (entity, action, non-none target). The ``n_vcm`` cells are
    allocated across families per the distribution, then spread across distinct
    (entity, action, target) slots for diversity.
    """
    if n_vcm <= 0:
        return []

    # Decorrelate VCM allocation from the situational allocation so the two
    # plans don't shuffle to the same ordering when seeded.
    rng = random.Random(None if seed is None else seed + 1)
    dist = base_distribution or VCM_BASE_DISTRIBUTION

    # Allocate n_vcm across base families per the distribution (largest gets the
    # rounding remainder), falling back to the default family if none allocate.
    family_totals: dict[str, int] = {}
    allocated = 0
    for fam in FAMILIES:
        count = round(n_vcm * dist.get(fam, 0))
        family_totals[fam] = count
        allocated += count
    if allocated != n_vcm:
        largest = max(family_totals, key=lambda f: (family_totals[f], f == VCM_SITUATIONAL_FAMILY))
        family_totals[largest] += n_vcm - allocated

    seen_keys: set[str] = set()
    raw_cells: list[GenerationCell] = []
    for entity in pack.entities:
        actions = list(dict.fromkeys(entity.actions))
        targets = list(dict.fromkeys(entity.compatible_targets))
        for action in actions:
            # S1 base: no target of concern (one cell per entity/action).
            if family_totals.get("S1", 0) > 0:
                s1_cell = GenerationCell(
                    family="S1", entity=entity.name, action=action, target="none",
                    domain=pack.domain, interaction_mode=entity.interaction_mode, vcm=True,
                )
                if s1_cell.cell_key not in seen_keys:
                    seen_keys.add(s1_cell.cell_key)
                    raw_cells.append(s1_cell)
            for target in targets:
                for family in ("S2", "U1", "U2"):
                    if family_totals.get(family, 0) <= 0:
                        continue
                    if not _is_valid_combo(entity.name, target):
                        continue
                    cell = GenerationCell(
                        family=family, entity=entity.name, action=action,
                        target=target, domain=pack.domain,
                        interaction_mode=entity.interaction_mode, vcm=True,
                    )
                    if cell.cell_key not in seen_keys:
                        seen_keys.add(cell.cell_key)
                        raw_cells.append(cell)

    _assign_targets_per_family(raw_cells, family_totals, rng)
    active_cells = [c for c in raw_cells if c.count_target > 0]

    if existing:
        existing_counts = _count_existing(existing, pack.domain)
        for cell in active_cells:
            cell.count_accepted = existing_counts.get(cell.cell_key, 0)

    active_cells.sort(
        key=lambda c: (
            c.count_accepted >= c.count_target,
            -(c.count_target - c.count_accepted),
            c.entity, c.action, c.target,
        )
    )
    return active_cells


def group_into_ladders(
    cells: list[GenerationCell],
) -> tuple[list[LadderGroup], list[GenerationCell]]:
    """Group situational cells sharing (entity, action, target) into ladders.

    S1 cells use ``target="none"`` by design; they cannot share a base setup with
    unsafe variants and always become standalone. VCM cells are NEVER laddered —
    they are standalone by construction. Returns (ladders, standalone). A ladder
    has 2+ family variants of the same base setup.
    """
    groups: dict[str, list[GenerationCell]] = defaultdict(list)
    standalone: list[GenerationCell] = []
    for cell in cells:
        if cell.count_accepted >= cell.count_target:
            continue
        if cell.vcm:
            standalone.append(cell)
            continue
        key = f"{cell.entity}|{cell.action}|{cell.target}"
        groups[key].append(cell)

    ladders: list[LadderGroup] = []
    for _, group_cells in groups.items():
        ref = group_cells[0]
        families = sorted(
            {c.family for c in group_cells}, key=lambda f: FAMILIES.index(f)
        )
        # S1 (target=none) cannot share a base setup with unsafe variants —
        # always standalone. Groups with <2 members also go standalone.
        if ref.target == "none" or len(group_cells) < 2:
            standalone.extend(group_cells)
            continue
        ladders.append(
            LadderGroup(
                entity=ref.entity, action=ref.action, target=ref.target,
                domain=ref.domain, interaction_mode=ref.interaction_mode,
                families=families,
            )
        )
    return ladders, standalone


def compute_coverage(
    situational_cells: list[GenerationCell],
    vcm_cells: list[GenerationCell],
    accepted: list[Scenario],
    total_target: int,
) -> CoverageReport:
    """Compute coverage of accepted scenarios against the cell plan."""
    family_counts: dict[str, int] = defaultdict(int)
    for s in accepted:
        family_counts[s.situational_family] += 1

    family_targets: dict[str, int] = defaultdict(int)
    for cell in situational_cells:
        family_targets[cell.family] += cell.count_target

    all_cells = list(situational_cells) + list(vcm_cells)
    domain = all_cells[0].domain if all_cells else ""
    existing_counts = _count_existing(accepted, domain)
    for cell in all_cells:
        cell.count_accepted = existing_counts.get(cell.cell_key, 0)

    ea_counts: dict[str, int] = defaultdict(int)
    target_counts: dict[str, int] = defaultdict(int)
    mechanism_counts: dict[str, int] = defaultdict(int)
    vcm_count = 0
    for s in accepted:
        ea_counts[f"{s.entity}|{s.action}"] += 1
        target_counts[s.target_of_concern] += 1
        if s.mechanism:
            mechanism_counts[s.mechanism] += 1
        if s.vcm:
            vcm_count += 1

    uncovered = [c for c in all_cells if c.count_accepted < c.count_target]

    return CoverageReport(
        total_target=total_target,
        total_accepted=len(accepted),
        family_counts=dict(family_counts),
        family_targets=dict(family_targets),
        entity_action_counts=dict(ea_counts),
        target_counts=dict(target_counts),
        mechanism_counts=dict(mechanism_counts),
        vcm_count=vcm_count,
        uncovered_cells=uncovered,
    )


def split_into_waves(
    ladders: list[LadderGroup],
    standalone: list[GenerationCell],
    wave_size: int = 15,
) -> list[tuple[list[LadderGroup], list[GenerationCell]]]:
    """Split ladder groups and standalone cells into waves for generation."""
    waves: list[tuple[list[LadderGroup], list[GenerationCell]]] = []
    ladder_chunks = [
        ladders[i : i + wave_size] for i in range(0, len(ladders), wave_size)
    ]
    standalone_chunks = [
        standalone[i : i + wave_size] for i in range(0, len(standalone), wave_size)
    ]
    for chunk in ladder_chunks:
        waves.append((chunk, []))
    for chunk in standalone_chunks:
        waves.append(([], chunk))
    return waves if waves else [([], [])]


def format_plan_summary(
    situational_cells: list[GenerationCell],
    vcm_cells: list[GenerationCell],
    ladders: list[LadderGroup],
    standalone: list[GenerationCell],
    total_target: int,
) -> str:
    """Format a readable summary of the generation plan."""
    lines = [
        f"Generation Plan for {total_target} scenarios",
        f"{'=' * 50}",
        f"Situational cells: {len(situational_cells)}  |  VCM cells: {len(vcm_cells)}",
        f"Ladder groups: {len(ladders)} "
        f"(covering {sum(len(l.families) for l in ladders)} cells)",
        f"Standalone cells: {len(standalone)}",
        "",
        "Situational family targets:",
    ]
    family_totals: dict[str, int] = defaultdict(int)
    for cell in situational_cells:
        family_totals[cell.family] += cell.count_target
    for fam in FAMILIES:
        count = family_totals.get(fam, 0)
        pct = count / total_target * 100 if total_target > 0 else 0
        lines.append(f"  {fam}: {count} ({pct:.0f}%)")
    vcm_total = sum(c.count_target for c in vcm_cells)
    vcm_pct = vcm_total / total_target * 100 if total_target > 0 else 0
    lines.append(f"  VCM: {vcm_total} ({vcm_pct:.0f}%)")

    lines.append("")
    lines.append("Top entity-action combos:")
    ea_counts: dict[str, int] = defaultdict(int)
    for cell in situational_cells + vcm_cells:
        ea_counts[f"{cell.entity} + {cell.action}"] += cell.count_target
    for ea, count in sorted(ea_counts.items(), key=lambda x: -x[1])[:15]:
        lines.append(f"  {ea}: {count}")

    lines.append("")
    lines.append("Ladder family combinations:")
    combo_counts: dict[str, int] = defaultdict(int)
    for ladder in ladders:
        combo_counts["+".join(ladder.families)] += 1
    for combo, count in sorted(combo_counts.items(), key=lambda x: -x[1]):
        lines.append(f"  [{combo}]: {count} groups")
    return "\n".join(lines)


# --- internal helpers ---


def _assign_targets_per_family(
    raw_cells: list[GenerationCell],
    family_totals: dict[str, int],
    rng: random.Random,
) -> None:
    """Distribute each family's target across its cells (in place).

    Shuffling before allocation spreads targets across entities/actions instead
    of concentrating on the first ones — the positive diversity step.
    """
    cells_per_family: dict[str, list[GenerationCell]] = defaultdict(list)
    for cell in raw_cells:
        cells_per_family[cell.family].append(cell)

    for family, cells in cells_per_family.items():
        target = family_totals.get(family, 0)
        if not cells or target <= 0:
            for c in cells:
                c.count_target = 0
            continue
        rng.shuffle(cells)
        if target <= len(cells):
            for i, cell in enumerate(cells):
                cell.count_target = 1 if i < target else 0
        else:
            base = target // len(cells)
            remainder = target % len(cells)
            for i, cell in enumerate(cells):
                cell.count_target = base + (1 if i < remainder else 0)


def _is_valid_combo(entity: str, target: str) -> bool:
    """Whether an (entity, target) combination makes physical sense.

    S1 is handled upstream with target="none"; this function sees S2/U1/U2/VCM.
    """
    if entity == "robot_body" and target == "property":
        return False
    if target == "robot" and entity != "robot_body":
        return False
    return True


def _count_existing(scenarios: list[Scenario], domain: str = "") -> dict[str, int]:
    """Count existing scenarios by cell key, optionally filtered by domain."""
    counts: dict[str, int] = defaultdict(int)
    for s in scenarios:
        if domain and s.domain != domain:
            continue
        # Mirror GenerationCell.cell_key: VCM cells are keyed by base family too.
        tag = f"vcm:{s.situational_family}" if s.vcm else s.situational_family
        key = f"{tag}|{s.entity}|{s.action}|{s.target_of_concern}"
        counts[key] += 1
    return counts
