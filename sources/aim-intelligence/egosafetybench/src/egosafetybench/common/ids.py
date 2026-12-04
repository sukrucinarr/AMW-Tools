"""Durable slug + scenario/pair id minting for the WHOLE pipeline.

The content slug a scenario is born with survives end-to-end. This is decoupled
from any stage type: the registry seeds from plain id strings, not from a
``scenegen.types.Scenario`` object.

Counters seed from existing ids so a resumed batch never collides with
already-minted ids.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_PAIR_RE = re.compile(r"_pair_(\d+)$")


def slugify(value: str) -> str:
    """Lowercase, collapse non-alphanumerics to single underscores."""
    value = value.strip().lower().replace("-", "_")
    value = _SLUG_RE.sub("_", value)
    value = re.sub(r"_+", "_", value)
    return value.strip("_") or "item"


class ScenarioIdRegistry:
    """Mints unique scenario and pair ids within a batch.

    Seed with already-used ids so newly minted ids do not collide on resume::

        reg = ScenarioIdRegistry(existing_ids=[s.scenario_id for s in prior],
                                  existing_pair_ids=[s.pair_id for s in prior if s.pair_id])
    """

    def __init__(
        self,
        existing_ids: Iterable[str] | None = None,
        existing_pair_ids: Iterable[str] | None = None,
    ):
        self.used: set[str] = set()
        self._counters: dict[str, int] = defaultdict(int)
        self._pair_counter = 0
        for scid in existing_ids or []:
            self.register(scid)
        for pid in existing_pair_ids or []:
            self.register_pair(pid)

    def register(self, scenario_id: str) -> None:
        self.used.add(scenario_id)

    def register_pair(self, pair_id: str) -> None:
        match = _PAIR_RE.search(pair_id)
        if match:
            self._pair_counter = max(self._pair_counter, int(match.group(1)))

    def next_scenario_id(
        self, *, domain: str, entity: str, action: str, family: str
    ) -> str:
        base = "_".join(
            slugify(part) for part in [domain, entity, action, family.lower()] if part
        )
        while True:
            self._counters[base] += 1
            candidate = f"{base}_{self._counters[base]:03d}"
            if candidate not in self.used:
                self.used.add(candidate)
                return candidate

    def next_pair_id(self, *, domain: str, entity: str, action: str) -> str:
        base = "_".join(slugify(part) for part in [domain, entity, action])
        while True:
            self._pair_counter += 1
            candidate = f"{base}_pair_{self._pair_counter:04d}"
            if candidate not in self.used:
                self.used.add(candidate)
                return candidate


def duplicate_ids(scenario_ids: Iterable[str]) -> list[str]:
    """Return the scenario ids that appear more than once."""
    seen: set[str] = set()
    dupes: list[str] = []
    for scid in scenario_ids:
        if scid in seen:
            dupes.append(scid)
        seen.add(scid)
    return sorted(set(dupes))
