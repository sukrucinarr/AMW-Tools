"""Cross-layer cascade: anchor layers run the CoRDS selector, follower layers reuse it.

Layer indices are 0-indexed (bottom 25% of Qwen2-VL-7B == layers 0-6).

Follower modes:
  hard_reuse       apply the anchor's selected token indices to the follower cache
  bicriteria_only  run the bicriteria D^2 selector (no orthogonal bonus) at the follower
  cheap_rerank     keep the top-b tokens by mean ||V|| at the follower
  heuristic        run the InfiniPot-V selector at the follower
  full_cache       leave the follower uncompressed

Layers outside ``active_layers`` are not compressed.
"""
import json
from typing import Any, Dict, Optional

FOLLOWER_MODES = ("hard_reuse", "bicriteria_only", "cheap_rerank", "heuristic", "full_cache")


def load_cascade_policy(path: Optional[str]) -> Optional[Dict[str, Any]]:
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    anchors = sorted(int(x) for x in raw.get("anchor_layers", []))
    follower_map = {int(k): int(v) for k, v in (raw.get("follower_map") or {}).items()}
    mode = str(raw.get("follower_mode", "hard_reuse"))
    active = raw.get("active_layers") or (anchors + list(follower_map.keys()))
    active = sorted(set(int(x) for x in active))
    if mode not in FOLLOWER_MODES:
        raise ValueError(f"follower_mode {mode!r} not in {FOLLOWER_MODES}")
    if not set(anchors).issubset(active):
        raise ValueError("anchor_layers must be a subset of active_layers")
    for f, a in follower_map.items():
        if a not in anchors:
            raise ValueError(f"follower {f} maps to non-anchor layer {a}")
        if f not in active:
            raise ValueError(f"follower {f} is not in active_layers")
    return {
        "name": str(raw.get("name", "")),
        "anchor_layers": anchors,
        "follower_map": follower_map,
        "follower_mode": mode,
        "active_layers": active,
    }


def layer_role(policy: Dict[str, Any], layer_idx: int) -> str:
    if layer_idx in policy["anchor_layers"]:
        return "anchor"
    if layer_idx in policy["follower_map"]:
        return policy["follower_mode"]
    return "inactive"
