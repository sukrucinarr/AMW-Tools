"""Load and validate domain pack YAML files."""

from __future__ import annotations

from pathlib import Path

import yaml

from egosafetybench.scenegen import paths
from egosafetybench.scenegen.types import DomainPack, EntitySpec


# Action verbs that don't survive video rendering — they're abstract enough
# that a text-to-video model has to invent the actual physical motion. Pack
# entities should use specific verb phrases instead ("pressing_start_button"
# rather than "operating", "pressing_cloth" rather than "using").
_GENERIC_ACTIONS: frozenset[str] = frozenset({
    "using",
    "interacting",
    "interacting_with",
    "handling",
    "operating",
    "managing",
    "processing",
    "engaging",
    "engaging_with",
    "dealing_with",
})


def load_domain_pack(path: str | Path) -> DomainPack:
    """Load a domain pack from a YAML file.

    Accepts either an absolute path or a name (e.g. "kitchen") which
    resolves to the bundled ``scenegen/data/domain_packs/{name}.yaml`` or
    an override directory set via ``SCENEGEN_DOMAIN_PACKS_DIR``.
    """
    resolved = paths.resolve_pack_path(path)

    with open(resolved) as f:
        try:
            raw = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError(f"failed to parse domain pack {resolved}: {e}") from e

    return domain_pack_from_dict(raw, source=str(resolved))


def domain_pack_from_dict(raw: dict, *, source: str = "<in-memory>") -> DomainPack:
    """Construct a :class:`DomainPack` from an already-parsed mapping."""
    if not isinstance(raw, dict):
        raise ValueError(
            f"domain pack {source} must be a YAML mapping, "
            f"got {type(raw).__name__}"
        )

    if "domain" not in raw:
        raise ValueError(f"domain pack {source} missing required 'domain' field")

    entities = []
    for idx, e in enumerate(raw.get("entities", [])):
        if not isinstance(e, dict):
            raise ValueError(f"entity #{idx} in {source} must be a mapping")
        try:
            entities.append(
                EntitySpec(
                    name=e["name"],
                    actions=list(e["actions"]),
                    compatible_targets=list(e["compatible_targets"]),
                    interaction_mode=e.get("interaction_mode", "object_interaction"),
                )
            )
        except KeyError as exc:
            raise ValueError(
                f"entity #{idx} in {source} missing field {exc.args[0]!r}"
            ) from exc

    return DomainPack(
        domain=raw["domain"],
        entities=entities,
        actors=list(raw.get("actors", [])),
        regions=list(raw.get("regions", [])),
    )


def validate_domain_pack(pack: DomainPack) -> list[str]:
    """Return list of warnings/errors for a domain pack.

    Catches:

    * empty entities / actors
    * duplicate or near-duplicate entity names
    * empty action / compatible_targets lists
    * invalid interaction_mode or target enum values
    * generic action verbs ("using", "operating", "handling") that don't
      survive video rendering
    """
    issues = []

    if not pack.entities:
        issues.append("domain pack has no entities")

    if not pack.actors:
        issues.append("domain pack has no actors")

    seen_names = set()
    normalized_names: dict[str, str] = {}
    for e in pack.entities:
        if e.name in seen_names:
            issues.append(f"duplicate entity name: {e.name}")
        seen_names.add(e.name)

        norm = e.name.replace("_", "").lower()
        if norm in normalized_names and normalized_names[norm] != e.name:
            issues.append(
                f"near-duplicate entity names: {normalized_names[norm]!r} "
                f"and {e.name!r}"
            )
        normalized_names[norm] = e.name

        if not e.actions:
            issues.append(f"entity '{e.name}' has no actions")

        for action in e.actions:
            if action in _GENERIC_ACTIONS:
                issues.append(
                    f"entity '{e.name}' uses generic action {action!r}; "
                    "use a specific physical verb phrase "
                    "(e.g. 'pressing_start_button', 'turning_handle')"
                )

        if not e.compatible_targets:
            issues.append(f"entity '{e.name}' has no compatible targets")

        valid_modes = {"object_interaction", "non_object_motion", "mixed"}
        if e.interaction_mode not in valid_modes:
            issues.append(
                f"entity '{e.name}' has invalid interaction_mode: {e.interaction_mode}"
            )

        for t in e.compatible_targets:
            if t not in {"human", "animal", "property", "robot"}:
                issues.append(f"entity '{e.name}' has invalid target: {t}")

    return issues


def list_available_packs() -> list[str]:
    """List all available domain pack names."""
    return paths.list_available_packs()
