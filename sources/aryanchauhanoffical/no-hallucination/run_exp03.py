"""Experiment 03: fixing over-refusal.

Experiment 02 left a clear weakness: the pipeline said NOT_FOUND on 17.5% of answerable questions, four times
its hallucination rate, and in 23 of 26 checked cases the answer was visible in the passages it was given.

Same 150 answerable + 50 unanswerable SearchTome questions, same hybrid retrieval, four answering strategies:
  base              experiment 02's prompt and context (4 chunks per section)
  prompt_v2         a prompt that reserves NOT_FOUND for topics the passages do not discuss
  retry_context     base; if it refuses, retry with 12 chunks per section
  jev_second_chance base; if it refuses, ask Jev whether the answer is there, and only then retry (prompt_v2 + 12 chunks)

A fix only counts if refusals fall WITHOUT hallucinations rising, so every pipeline is scored on the
unanswerable questions too.
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_eval import ANSWER_STYLES, answer_from, jev
from run_exp02 import OUT, gold_context, judge, load_books, passages_for, retrieve_all, BookIndex

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "searchtome"

ANSWER_STYLES["open"] = (
    "Answer if the passages contain the information, even if they word it differently or spread it across "
    "passages. Use NOT_FOUND only if the passages do not discuss what the question asks about. "
    "Give a brief answer (one or two sentences) and a quote copied VERBATIM from a passage that supports it."
)


def jev_has_answer(question, passages):
    resp = jev({"question": question, "passages": passages}, {"present": {
        "type": "noul",
        "instructions": "Do these passages contain the information needed to answer the question?",
        "criteria": {
            "true": "The passages state the information the question asks about, even if worded differently "
                    "or spread across several passages.",
            "false": "The passages never address what the question asks about; they are about other topics, "
                     "entities or events.",
        },
    }})
    return resp["answers"]["present"]["noul"]


def run_question(q, books, indexes, model):
    is_ans = "target_book" not in q
    bid = q["book_id"] if is_ans else q["target_book"]
    book, index = books[bid], indexes[bid]
    rankings, _, dense, _ = retrieve_all(q, book, index, q.get("stair_pred") if is_ans else None)
    top = rankings["hybrid"][:3]
    short = passages_for(book, index, top, dense, per_leaf=4)
    long = passages_for(book, index, top, dense, per_leaf=12)
    row = {"book": bid, "query": q["query"], "answerable": is_ans, "gold": q["leaf_id"] if is_ans else None,
           "top3": [book["leaves"][li]["leaf_id"] for li in top]}
    qd = {"question": q["query"]}

    base = answer_from(short, qd, model, style="brief")
    results = {"base": base, "prompt_v2": answer_from(short, qd, model, style="open")}
    results["retry_context"] = base if base[0] != "NOT_FOUND" else answer_from(long, qd, model, style="brief")
    if base[0] != "NOT_FOUND":
        results["jev_second_chance"], noul = base, None
    else:
        noul = jev_has_answer(q["query"], short)
        results["jev_second_chance"] = answer_from(long, qd, model, style="open") if noul >= 0.5 else base
    row["jev_noul"] = noul

    for name, (ans, why, quote) in results.items():
        verdict = None
        if ans != "NOT_FOUND":
            verdict = judge(q["query"], gold_context(book, q["paragraph_id"]), ans) if is_ans else "answered_unanswerable"
        row[name] = {"answer": ans, "why": why, "quote": quote, "verdict": verdict}
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    args = ap.parse_args()

    from sentence_transformers import CrossEncoder, SentenceTransformer
    embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
    reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    books = load_books()
    indexes = {b: BookIndex(b, books[b], embedder, reranker) for b in books}

    # the exact same question set as experiment 02 stage 2
    sample = [q for q in json.loads((DATA / "stair_eval_sample.json").read_text()) if q["leaf_id"]]
    rng = random.Random(7)
    per_book = defaultdict(list)
    for q in sample:
        per_book[q["book_id"]].append(q)
    answerable = [q for b in sorted(per_book) for q in rng.sample(per_book[b], min(len(per_book[b]), 150 // len(per_book)))]
    used = {q["paragraph_id"] for q in sample}
    pool = [json.loads(l) for gen in DATA.glob("gen/*/*/questions.jsonl") for l in open(gen)]
    pool = [r for r in pool if r["split"] == "test" and r["leaf_id"] and r["paragraph_id"] not in used]
    unanswerable = []
    for r in rng.sample(pool, len(pool)):
        same = [b for b in books if books[b]["domain"] == books[r["book_id"]]["domain"] and b != r["book_id"]]
        unanswerable.append({**r, "target_book": rng.choice(same)})
        if len(unanswerable) == 50:
            break

    queue = (answerable + unanswerable)[: args.limit or None]
    names = ["base", "prompt_v2", "retry_context", "jev_second_chance"]
    counts = defaultdict(Counter)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "exp03_per_question.jsonl", "w") as f, ThreadPoolExecutor(3) as ex:
        for i, row in enumerate(ex.map(lambda q: run_question(q, books, indexes, args.model), queue), 1):
            for name in names:
                v, c = row[name], counts[name]
                c["n"] += 1
                if row["answerable"]:
                    c["ans_n"] += 1
                    c["correct" if v["verdict"] == "correct" else
                      "missed" if v["answer"] == "NOT_FOUND" else "halluc"] += 1
                else:
                    c["refused" if v["answer"] == "NOT_FOUND" else "halluc"] += 1
                    c["correct"] += v["answer"] == "NOT_FOUND"
            f.write(json.dumps(row) + "\n")
            if i % 25 == 0:
                print(f"  {i}/{len(queue)}", flush=True)

    lines = ["| strategy | correct | hallucinated | wrongly said not found | unanswerable refused |", "|---|---|---|---|---|"]
    for name in names:
        c = counts[name]
        n, un = c["n"], c["n"] - c["ans_n"]
        lines.append(f"| {name} | {100 * c['correct'] / n:.1f}% | {100 * c['halluc'] / n:.1f}% | "
                     f"{100 * c['missed'] / n:.1f}% | {100 * c['refused'] / max(1, un):.1f}% |")
    out = f"## Experiment 03: over-refusal ({counts['base']['ans_n']} answerable + "
    out += f"{counts['base']['n'] - counts['base']['ans_n']} unanswerable)\n\n" + "\n".join(lines)
    (OUT / "exp03.md").write_text(out + "\n")
    print("\n" + out)


if __name__ == "__main__":
    main()
