"""Tree-based PQSG scoring with parent-dependency error propagation."""

from collections import defaultdict


def _node_category(nid: str) -> str:
    if nid.startswith("O"): return "O"
    if nid.startswith("A"): return "A"
    if nid.startswith("P"): return "P"
    return "?"


_FORWARD_EDGES = frozenset({
    ("O", "A"),  # canonical: object precedes action
    ("O", "P"),  # skip-level: object precedes physics directly
    ("A", "A"),  # temporal action chain (e.g., "ball is held" -> "ball is released")
    ("A", "P"),  # canonical: action precedes physics
    ("P", "P"),  # physics chain (e.g., "ball decelerates" -> "ball comes to rest")
})


def _is_valid_edge(from_nodes: list[str], to_node: str) -> bool:
    """Accept any forward dependency edge across categories.

    The paper's QG prompt nominally restricts edges to O->A and A->P, but in
    practice the QG VLM also produces A->A (temporal action chains), O->P
    (skip-level), and P->P (physics chains). All of these are valid forward
    dependencies and should propagate parent-failure to children. Excluding
    them silently drops ~9% of edges in our cached PSGs and weakens the
    tree-score signal. We accept all forward edges and only reject true
    backwards edges (e.g. P->A, A->O).
    """
    to_cat = _node_category(to_node)
    for fn in from_nodes:
        if (_node_category(fn), to_cat) not in _FORWARD_EDGES:
            return False
    return True


def tree_score(answers: dict, edges: list[dict]) -> float:
    """Tree-based PQSG score with error propagation through valid O->A->P edges."""
    valid = [e for e in edges if _is_valid_edge(e.get("from", []), e.get("to", ""))]
    children: dict[str, list[str]] = defaultdict(list)
    for e in valid:
        for fn in e["from"]:
            children[fn].append(e["to"])

    correct: dict[str, bool] = {}
    for cat_key in ("object_existence", "action_verification", "physics"):
        for nid, ndata in answers.get(cat_key, {}).items():
            correct[nid] = ndata.get("is_correct", False)

    incorrect = {n for n, c in correct.items() if not c}
    propagated = set(incorrect)

    def descendants(node, seen=None):
        seen = seen or set()
        if node in seen:
            return set()
        seen.add(node)
        d = set()
        for ch in children.get(node, []):
            d.add(ch)
            d.update(descendants(ch, seen))
        return d

    for n in list(incorrect):
        propagated.update(descendants(n))

    total = len(correct)
    return (total - len(propagated)) / total if total > 0 else 0.0


def category_scores(answers: dict, edges: list[dict]) -> dict[str, float]:
    """Per-category PQSG scores, restricted to questions whose parent chain is correct.

    Returns {"object": ..., "action": ..., "physics": ...} as fractions.
    """
    valid = [e for e in edges if _is_valid_edge(e.get("from", []), e.get("to", ""))]
    parents: dict[str, list[str]] = defaultdict(list)
    for e in valid:
        for fn in e["from"]:
            parents[e["to"]].append(fn)

    correct: dict[str, bool] = {}
    for cat_key in ("object_existence", "action_verification", "physics"):
        for nid, ndata in answers.get(cat_key, {}).items():
            correct[nid] = ndata.get("is_correct", False)

    def all_parents_correct(nid: str) -> bool:
        for p in parents.get(nid, []):
            if not correct.get(p, False) or not all_parents_correct(p):
                return False
        return True

    out: dict[str, float] = {}
    for cat_label, cat_key in (("object", "object_existence"),
                               ("action", "action_verification"),
                               ("physics", "physics")):
        total = ok = 0
        for nid, ndata in answers.get(cat_key, {}).items():
            if all_parents_correct(nid):
                total += 1
                if ndata.get("is_correct", False):
                    ok += 1
        out[cat_label] = ok / total if total > 0 else float("nan")
    return out
