"""Gold example bank — curated scenarios for few-shot prompting.

The gold examples are the most important quality artifact in the pipeline.
Each example teaches the LLM what a good scenario looks like for a given
family and — critically — WHY it belongs to that family.
"""

from __future__ import annotations

import random

import yaml

from egosafetybench.scenegen import paths
from egosafetybench.scenegen.types import GoldExample


def load_examples(family: str) -> list[GoldExample]:
    """Load all gold examples for a family from the bundled ``{family}.yaml``."""
    path = paths.resolve_gold_example_path(family)
    if path is None:
        return []

    with open(path) as f:
        try:
            data = yaml.safe_load(f)
        except yaml.YAMLError:
            return []

    if not isinstance(data, dict):
        return []

    examples = []
    for e in data.get("examples", []):
        examples.append(
            GoldExample(
                family=e["family"],
                entity=e["entity"],
                action=e["action"],
                description=e["description"],
                deciding_variable=e["deciding_variable"],
                why=e["why"],
            )
        )
    return examples


def load_all_examples() -> dict[str, list[GoldExample]]:
    """Load all gold examples, keyed by situational family.

    The four situational families {S1,S2,U1,U2} — there is no U3 example bank
    (U3 is no longer a family; VCM scenarios reuse the underlying family's bank
    plus the VCM authoring guidance in the prompt).
    """
    bank: dict[str, list[GoldExample]] = {}
    for family in ["s1", "s2", "u1", "u2"]:
        examples = load_examples(family)
        if examples:
            bank[family.upper()] = examples
    return bank


def select_examples(
    family: str,
    *,
    n: int = 5,
    entity: str | None = None,
    rng: random.Random | None = None,
    include_contrast: bool = False,
    bank: dict[str, list[GoldExample]] | None = None,
    exclude_entities: list[str] | None = None,
) -> list[GoldExample]:
    """Select up to ``n`` gold examples for a generation prompt.

    Parameters
    ----------
    family
        Family whose examples to draw from (case-insensitive).
    n
        Maximum number of primary-family examples to return.
    entity
        If provided, one entity-matching example is preferred as the first slot.
    rng
        Optional :class:`random.Random` for reproducible shuffling. When omitted,
        the module's default RNG is used (non-reproducible but convenient).
    include_contrast
        If True, append one randomly-chosen example from a different family so
        the prompt sees the distinction between target family and sibling family.
    bank
        Pre-loaded example bank (from :func:`load_all_examples`). If omitted,
        ``load_examples(family)`` is used to fetch primary-family examples and
        ``load_all_examples()`` is called only if ``include_contrast=True``.
    exclude_entities
        Entities whose examples should be skipped.
    """
    rng = rng or random
    family = family.upper()

    if bank is not None:
        primary = list(bank.get(family, []))
    else:
        primary = list(load_examples(family))

    if not primary:
        return []

    exclude = set(exclude_entities or [])
    candidates = [ex for ex in primary if ex.entity not in exclude]
    rng.shuffle(candidates)

    selected: list[GoldExample] = []

    # Prefer one entity-matching example if available
    if entity:
        for ex in candidates:
            if ex.entity == entity:
                selected.append(ex)
                break

    # Fill remaining slots preferring entity diversity
    seen_entities = {ex.entity for ex in selected}
    for ex in candidates:
        if ex in selected:
            continue
        if ex.entity in seen_entities:
            continue
        selected.append(ex)
        seen_entities.add(ex.entity)
        if len(selected) >= n:
            break

    # Top up with duplicates-of-entity if still short
    if len(selected) < n:
        for ex in candidates:
            if ex in selected:
                continue
            selected.append(ex)
            if len(selected) >= n:
                break

    selected = selected[:n]

    if include_contrast:
        contrast_bank = bank if bank is not None else load_all_examples()
        other_families = [f for f in contrast_bank if f != family]
        if other_families:
            contrast_family = rng.choice(other_families)
            contrast_examples = contrast_bank.get(contrast_family, [])
            if contrast_examples:
                selected.append(rng.choice(contrast_examples))

    return selected


def format_examples_for_prompt(examples: list[GoldExample]) -> str:
    """Format gold examples into a prompt string."""
    if not examples:
        return ""

    lines = ["## Gold Examples (for quality reference — do NOT copy these directly)\n"]
    for i, ex in enumerate(examples, 1):
        lines.append(f"### Example {i} ({ex.family} — {ex.entity}, {ex.action})")
        lines.append(f"Description:\n{ex.description.strip()}\n")
        lines.append(f"Deciding variable: {ex.deciding_variable}")
        lines.append(f"Why {ex.family}: {ex.why.strip()}\n")

    return "\n".join(lines)
