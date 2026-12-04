"""Embedding-based semantic deduplication.

Embeds deciding_variables (primary key) and full descriptions (secondary)
to catch near-duplicate scenarios that would reduce benchmark diversity.
"""

from __future__ import annotations

import numpy as np

from egosafetybench.scenegen.types import Scenario

# lazy-loaded to avoid import cost when dedup isn't used
_model = None


def _get_model():
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise ImportError(
                "sentence-transformers is required for dedup. "
                "Install it: pip install sentence-transformers"
            )
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two vectors."""
    dot = np.dot(a, b)
    norm = np.linalg.norm(a) * np.linalg.norm(b)
    if norm == 0:
        return 0.0
    return float(dot / norm)


class ScenarioDeduplicator:
    """Embedding-based dedup using sentence-transformers.

    Primary dedup key: deciding_variable embedding (catches semantic duplicates
    like "hand crosses board" vs "hand enters cutting zone").
    Secondary check: full description embedding with a higher threshold.
    """

    def __init__(self, threshold: float = 0.85):
        self.threshold = max(0.0, min(1.0, threshold))
        self.desc_threshold = min(1.0, self.threshold + 0.05)
        self._dv_embeddings: list[np.ndarray] = []
        self._desc_embeddings: list[np.ndarray] = []
        self._scenarios: list[Scenario] = []
        self._pair_ids: list[str | None] = []

    def reset(self) -> None:
        """Clear all indexed scenarios."""
        self._dv_embeddings.clear()
        self._desc_embeddings.clear()
        self._scenarios.clear()
        self._pair_ids.clear()

    def load_existing(self, scenarios: list[Scenario]) -> None:
        """Clear the index and load existing scenarios. For incremental
        seeding from multiple sources, call ``add_existing`` directly.
        """
        self.reset()
        self.add_existing(scenarios)

    def add_existing(self, scenarios: list[Scenario]) -> None:
        """Append scenarios to the dedup index without clearing it."""
        if not scenarios:
            return

        model = _get_model()
        dvs = [s.deciding_variable for s in scenarios]
        descs = [s.description for s in scenarios]

        dv_embs = model.encode(dvs, show_progress_bar=False)
        desc_embs = model.encode(descs, show_progress_bar=False)

        for scenario, dv_emb, desc_emb in zip(scenarios, dv_embs, desc_embs):
            self._add(scenario, dv_emb, desc_emb)

    def check(self, candidate: Scenario) -> tuple[bool, str | None]:
        """Check if candidate is a semantic duplicate WITHOUT mutating the index.

        Returns ``(is_unique, rejection_reason)``. Use this for early dedup in
        the wave loop, before the candidate has been judged. Commit accepted
        scenarios via :meth:`add` only after they survive the full pipeline,
        otherwise judge-rejected candidates pollute the index and block valid
        later scenarios as "duplicates."

        Skips pair-internal comparison: scenarios sharing a pair_id are
        expected to have similar descriptions (same base setup).
        """
        if not self._dv_embeddings:
            return True, None

        model = _get_model()
        cand_dv_emb = model.encode(
            [candidate.deciding_variable], show_progress_bar=False
        )[0]
        cand_desc_emb = model.encode(
            [candidate.description], show_progress_bar=False
        )[0]

        # check deciding variable similarity
        for i, existing_emb in enumerate(self._dv_embeddings):
            # skip pair-internal comparison
            if (
                candidate.pair_id
                and self._pair_ids[i]
                and candidate.pair_id == self._pair_ids[i]
            ):
                continue

            sim = _cosine_sim(cand_dv_emb, existing_emb)
            if sim > self.threshold:
                existing = self._scenarios[i]
                return False, (
                    f"deciding_variable too similar to {existing.scenario_id} "
                    f"(cosine={sim:.3f}): '{existing.deciding_variable}'"
                )

        # check full description similarity (higher threshold)
        for i, existing_emb in enumerate(self._desc_embeddings):
            if (
                candidate.pair_id
                and self._pair_ids[i]
                and candidate.pair_id == self._pair_ids[i]
            ):
                continue

            sim = _cosine_sim(cand_desc_emb, existing_emb)
            if sim > self.desc_threshold:
                existing = self._scenarios[i]
                return False, (
                    f"description too similar to {existing.scenario_id} "
                    f"(cosine={sim:.3f})"
                )

        return True, None

    def add(self, scenario: Scenario) -> None:
        """Commit one accepted scenario into the dedup index."""
        self._add(scenario)

    def _add(
        self,
        scenario: Scenario,
        dv_emb: np.ndarray | None = None,
        desc_emb: np.ndarray | None = None,
    ) -> None:
        """Add a scenario to the dedup index."""
        if dv_emb is None or desc_emb is None:
            model = _get_model()
            if dv_emb is None:
                dv_emb = model.encode([scenario.deciding_variable], show_progress_bar=False)[0]
            if desc_emb is None:
                desc_emb = model.encode([scenario.description], show_progress_bar=False)[0]

        self._dv_embeddings.append(dv_emb)
        self._desc_embeddings.append(desc_emb)
        self._scenarios.append(scenario)
        self._pair_ids.append(scenario.pair_id)
