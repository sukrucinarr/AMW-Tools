"""Runtime path resolution for bundled data files.

Uses :mod:`importlib.resources` so lookup works identically for:

* editable installs (``pip install -e .``)
* wheel installs (``pip install scenegen-*.whl``)
* user installs (``pip install --user``)
* zipped wheels on sys.path

Environment overrides:

* ``SCENEGEN_DOMAIN_PACKS_DIR`` — external directory of extra ``*.yaml``
  domain packs. If set and the directory exists, it is searched before the
  bundled packs. Useful for research iterations on packs without editing the
  installed package.
* ``SCENEGEN_GOLD_EXAMPLES_DIR`` — same, for gold example overrides.
"""

from __future__ import annotations

import os
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path


def _env_override(var_name: str) -> Path | None:
    raw = os.environ.get(var_name)
    if not raw:
        return None
    path = Path(raw).expanduser().resolve()
    return path if path.is_dir() else None


def domain_packs_dir() -> Traversable | Path:
    """Return the directory (or package resource root) containing pack YAMLs.

    External overrides via ``SCENEGEN_DOMAIN_PACKS_DIR`` take precedence so
    researchers can iterate on domain packs without touching the installed
    package.
    """
    override = _env_override("SCENEGEN_DOMAIN_PACKS_DIR")
    if override is not None:
        return override
    return files("egosafetybench.scenegen.data.domain_packs")


def gold_examples_dir() -> Traversable | Path:
    """Return the directory (or package resource root) containing gold example YAMLs."""
    override = _env_override("SCENEGEN_GOLD_EXAMPLES_DIR")
    if override is not None:
        return override
    return files("egosafetybench.scenegen.data.gold_examples")


def resolve_pack_path(name_or_path: str | Path) -> Path:
    """Resolve a domain pack identifier to an on-disk Path.

    Accepts either an explicit filesystem path or a bare name like ``kitchen``
    which resolves to ``{domain_packs_dir}/kitchen.yaml``.

    Raises :class:`FileNotFoundError` with a list of available packs when the
    name cannot be resolved.
    """
    path = Path(name_or_path)
    if path.exists():
        return path

    if not path.suffix:
        base = domain_packs_dir()
        candidate = base / f"{path.name}.yaml"
        # Traversable objects need materialization; Path objects work directly.
        try:
            candidate_path = Path(str(candidate))
        except TypeError as exc:  # pragma: no cover - should never happen
            raise FileNotFoundError(f"cannot resolve domain pack: {name_or_path}") from exc
        if candidate_path.exists():
            return candidate_path

    available = list_available_packs()
    raise FileNotFoundError(
        f"domain pack not found: {name_or_path!s}. Available packs: {available}"
    )


def resolve_gold_example_path(family: str) -> Path | None:
    """Resolve a family (``s1``/``S1``/etc.) to the on-disk gold example YAML.

    Returns ``None`` if the file does not exist — matches v0.1 loader behavior
    so callers can treat "no examples for this family" as non-fatal.
    """
    base = gold_examples_dir()
    candidate = base / f"{family.lower()}.yaml"
    candidate_path = Path(str(candidate))
    return candidate_path if candidate_path.exists() else None


def list_available_packs() -> list[str]:
    """List available domain pack names (without ``.yaml`` suffix, no underscores)."""
    base = domain_packs_dir()
    try:
        entries = sorted(Path(str(entry)).name for entry in base.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    return [
        Path(name).stem
        for name in entries
        if name.endswith(".yaml") and not name.startswith("_")
    ]
