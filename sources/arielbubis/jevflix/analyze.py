"""Post-hoc analysis of an evaluate.py results file. No API calls.

    python analyze.py eval/results_k100.json

1. Confidence-threshold sweep: for each threshold, how many queries would take the fast path and
   how often the fast-path pick is the target (fast-path precision). Since the pipeline's pick is
   Jev's argmax regardless of path, hit@1 is threshold-independent; the threshold only trades
   latency (fast vs System 2) against the risk of confidently recommending a miss.
2. Miss breakdown: retrieval miss (target not in top-k) vs Jev miss (target reachable, not chosen),
   with the target's rank in Jev's shortlist when available.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from movie_rec.config import get_settings
from movie_rec.data_loader import load_movies
from movie_rec.evaluate import classify_miss

THRESHOLDS = [0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]


def main(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    a = data["results"]["A"]
    c = data["results"]["C"]
    if not c:
        sys.exit("no Jev results (system C) in file")
    s = get_settings()
    movies = {m.movie_id: m for m in load_movies(s.movies_csv, s.credits_csv)}
    titles = {i: m.title for i, m in movies.items()}
    reach = {r["query"]: r["target_in_topk"] for r in a}
    n = len(c)

    # ---- 1. threshold sweep ------------------------------------------------
    print(f"{n} Jev-evaluated queries\n")
    print("threshold  fast%   fast_hit@1  fast_n  sys2_n  sys2_hit@1   overall hit@1")
    for t in THRESHOLDS:
        fast = [r for r in c if r["confidence"] >= t]
        slow = [r for r in c if r["confidence"] < t]
        fh = sum(r["top1_id"] == r["target_id"] for r in fast)
        sh = sum(r["top1_id"] == r["target_id"] for r in slow)
        fp = fh / len(fast) if fast else float("nan")
        sp = sh / len(slow) if slow else float("nan")
        print(
            f"  {t:.2f}    {len(fast)/n:5.0%}   {fp:8.0%}     {len(fast):3d}    {len(slow):3d}     {sp:6.0%}       {(fh+sh)/n:.1%}"
        )

    hits = sorted((r["confidence"], titles.get(r["target_id"], "?")) for r in c if r["top1_id"] == r["target_id"])
    misses = sorted((r["confidence"], titles.get(r["target_id"], "?"), titles.get(r["top1_id"], "?")) for r in c if r["top1_id"] != r["target_id"])
    print("\nconfidence of HITS  :", " ".join(f"{cf:.2f}" for cf, _ in hits))
    print("confidence of MISSES:", " ".join(f"{cf:.2f}" for cf, _, _ in misses))
    high_conf_misses = [(cf, tg, pk) for cf, tg, pk in misses if cf >= 0.70]
    if high_conf_misses:
        print("\nconfident misses (>=0.70) - the cost of lowering the threshold:")
        for cf, tg, pk in high_conf_misses:
            print(f"  conf={cf:.2f}  target={tg!r:40} picked={pk!r}")

    # ---- 2. miss breakdown -------------------------------------------------
    retrieval_miss, jev_miss = [], []
    for r in c:
        if r["top1_id"] == r["target_id"]:
            continue
        (jev_miss if reach.get(r["query"]) else retrieval_miss).append(r)
    reachable = sum(bool(v) for v in reach.values())
    jev_hits_reachable = sum(r["top1_id"] == r["target_id"] for r in c if reach.get(r["query"]))
    in_top5_reachable = sum(r["target_id"] in r["top5_ids"] for r in c if reach.get(r["query"]))

    print(f"\n--- misses: {len(retrieval_miss) + len(jev_miss)} / {n}")
    print(f"retrieval misses (target not in top-k)  : {len(retrieval_miss)}  -> fix by better embeddings / larger k, Jev cannot help")
    print(f"Jev misses (target reachable, not picked): {len(jev_miss)}")
    print(f"\nconditional on target reachable ({reachable} queries):")
    print(f"  Jev hit@1 | reachable = {jev_hits_reachable}/{reachable} = {jev_hits_reachable/reachable:.0%}")
    print(f"  Jev hit@5 | reachable = {in_top5_reachable}/{reachable} = {in_top5_reachable/reachable:.0%}")

    if jev_miss:
        buckets = {"twin": [], "near": [], "blind": []}
        for r in jev_miss:
            kind = classify_miss(r["query"], movies[r["target_id"]], movies[r["top1_id"]], r["top5_ids"])
            buckets[kind].append(r)
        strict_hits = n - len(retrieval_miss) - len(jev_miss)
        soft_hits = strict_hits + len(buckets["twin"])
        print(
            f"\nJev miss buckets: twin={len(buckets['twin'])} (pick also satisfies the query - label ambiguity)  "
            f"near={len(buckets['near'])} (target at rank 2-3)  blind={len(buckets['blind'])} (no usable signal)"
        )
        print(f"soft hit@1 (strict + twin) = {soft_hits}/{n} = {soft_hits/n:.1%}   strict = {strict_hits/n:.1%}")
        print("\nJev misses detail (rank = target position in Jev top-5, '-' = outside):")
        for kind in ("blind", "near", "twin"):
            for r in buckets[kind]:
                rank = r["top5_ids"].index(r["target_id"]) + 1 if r["target_id"] in r["top5_ids"] else "-"
                print(f"  [{kind:5}] conf={r['confidence']:.2f} rank={rank}  target={titles.get(r['target_id'],'?')!r:40} picked={titles.get(r['top1_id'],'?')!r}")
                print(f"          q: {r['query']}")
    if retrieval_miss:
        print("\nretrieval misses:")
        for r in retrieval_miss:
            print(f"  target={titles.get(r['target_id'],'?')!r:40} q: {r['query']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("eval/results_k100.json"))
