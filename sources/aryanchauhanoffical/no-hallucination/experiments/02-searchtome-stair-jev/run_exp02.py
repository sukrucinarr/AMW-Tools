"""Experiment 02: combine IBM's STAIR (table-of-contents retrieval) with hybrid search and Jev, on SearchTome.

Data: community rebuild of IBM's SearchTome (huggingface.co/datasets/SGK86/searchtome-subset): 6 open
textbooks with real tables of contents, plus a finetuned STAIR model's predictions for 575 test questions.
Retrieval is within each question's book, as in the paper.

Stage 1 (retrieval, 518 labelled questions): which method puts the gold ToC section first / in the top 3?
  bm25            BM25 over whole sections (the rebuild's baseline)
  hybrid          chunk-level BM25 + embeddings (RRF) -> cross-encoder            (experiment 01's baseline)
  stair           the finetuned STAIR model's prediction (top 1 only)
  jev_toc         zero-shot Jev routing: chapter -> section, beam of 3 chapters
  jev_rerank      hybrid top 10 re-ranked by Jev pairwise yes/no scores
  combined_ce     STAIR + jev_toc top 3 + hybrid top 10, re-ranked by the cross-encoder  (no Jev in the final step)
  combined_jev    same candidates, re-ranked by Jev pairwise scores
  combined_nostair_jev   jev_toc + hybrid only (what you can run without training STAIR)

Stage 2 (answers, 150 answerable + 50 unanswerable): hybrid vs combined_jev end to end, answer must quote its
source (1-2 sentence answers; the quote must be verbatim), graded by a stronger Gemini model against the source paragraph. Unanswerable questions are test questions
from another book in the same domain; there is no STAIR prediction for them, so combined uses jev_toc + hybrid.
"""

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from run_eval import (CACHE, answer_from, cached, gemini_json, jev_choose, jev_pair_score, pool_map,
                      tokenize)

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "searchtome"
OUT = ROOT / "results" / "exp02"
CHUNK_WORDS = 200
JUDGE_MODEL = "gemini-3.6-flash"
TORCH = threading.Lock()  # local models are not shared across threads


# ---------- data ----------

def load_books():
    books = {}
    for toc_path in sorted(DATA.glob("data/*/*/toc.json")):
        domain, book_id = toc_path.parts[-3], toc_path.parts[-2]
        titles, counters = {}, []
        for e in json.loads(toc_path.read_text())["toc"]:  # dotted ToC numbering == leaf_id scheme (verified 1476/1476)
            counters = counters[: e["level"]] + [0] * max(0, e["level"] - len(counters))
            counters[e["level"] - 1] += 1
            titles[".".join(map(str, counters))] = e["title"]
        leaves = [json.loads(l) for l in open(DATA / "gen" / domain / book_id / "leaf_docs.jsonl")]
        chunks = []  # (leaf index, text)
        for li, leaf in enumerate(leaves):
            words = leaf["text"].split()
            for s in range(0, max(1, len(words)), CHUNK_WORDS):
                chunks.append((li, " ".join(words[s: s + CHUNK_WORDS])))
        blocks = [json.loads(l) for l in open(toc_path.parent / "content.jsonl")]
        books[book_id] = {"domain": domain, "titles": titles, "leaves": leaves, "chunks": chunks,
                          "leaf_idx": {l["leaf_id"]: i for i, l in enumerate(leaves)},
                          "block_pos": {b["id"]: i for i, b in enumerate(blocks)}, "blocks": blocks}
    return books


def path_title(book, leaf_id):
    parts = leaf_id.split(".")
    return " > ".join(book["titles"].get(".".join(parts[: i + 1]), "?") for i in range(len(parts)))


def gold_context(book, paragraph_id, min_words=400):
    pos = book["block_pos"][paragraph_id]
    text = []
    while pos < len(book["blocks"]) and len(" ".join(text).split()) < min_words:
        text.append(book["blocks"][pos]["text"])
        pos += 1
    return " ".join(text)


# ---------- retrieval ----------

class BookIndex:
    def __init__(self, book_id, book, embedder, reranker):
        self.book, self.embedder, self.reranker = book, embedder, reranker
        self.leaf_bm25 = BM25Okapi([tokenize(l["text"]) for l in book["leaves"]])
        self.chunk_bm25 = BM25Okapi([tokenize(t) for _, t in book["chunks"]])
        self.chunk_leaf = np.array([li for li, _ in book["chunks"]])
        emb_path = CACHE / f"emb_exp02_{book_id}_{len(book['chunks'])}.npy"
        if emb_path.exists():
            self.emb = np.load(emb_path)
        else:
            self.emb = embedder.encode([t for _, t in book["chunks"]], normalize_embeddings=True, batch_size=32)
            CACHE.mkdir(exist_ok=True)
            np.save(emb_path, self.emb)

    def _leaf_max(self, chunk_scores):
        best = np.full(len(self.book["leaves"]), -np.inf)
        np.maximum.at(best, self.chunk_leaf, chunk_scores)
        return best

    def query(self, question):
        """Returns bm25 ranking, hybrid ranking (top 20, cross-encoded), and each leaf's best chunk for this query."""
        with TORCH:
            q = self.embedder.encode("Represent this sentence for searching relevant passages: " + question,
                                     normalize_embeddings=True)
        dense = self.emb @ q
        leaf_dense = self._leaf_max(dense)
        leaf_sparse = self._leaf_max(self.chunk_bm25.get_scores(tokenize(question)))
        rrf = Counter()
        for scores in (leaf_dense, leaf_sparse):
            for rank, li in enumerate(np.argsort(-scores)[:50]):
                rrf[int(li)] += 1 / (60 + rank)
        pool = [li for li, _ in rrf.most_common(20)]
        best_chunk = {}
        for ci in np.argsort(-dense):  # highest-similarity chunk per leaf
            li = int(self.chunk_leaf[ci])
            best_chunk.setdefault(li, self.book["chunks"][ci][1])
        with TORCH:
            ce = self.reranker.predict([(question, best_chunk[li]) for li in pool])
        hybrid = [pool[i] for i in np.argsort(-ce)]
        bm25 = [int(i) for i in np.argsort(-self.leaf_bm25.get_scores(tokenize(question)))]
        return bm25, hybrid, best_chunk, dense

    def cross_encode(self, question, leaf_ids, best_chunk):
        with TORCH:
            scores = self.reranker.predict([(question, best_chunk[li]) for li in leaf_ids])
        return [leaf_ids[i] for i in np.argsort(-scores)]


def jev_toc_route(book, question, beam=3):
    """Zero-shot ToC routing: pick chapters, then sections inside them; path score = geometric mean."""
    leaf_ids = [l["leaf_id"] for l in book["leaves"]]
    by_chapter = defaultdict(list)
    for lid in leaf_ids:
        by_chapter[lid.split(".")[0]].append(lid)
    chapters = {}
    for ch, members in by_chapter.items():
        sub = "; ".join(book["titles"].get(m, "") for m in members if m != ch)[:600]
        chapters[f"c{ch}"] = book["titles"].get(ch, "?") + (f" (sections: {sub})" if sub else "")
    ch_probs = jev_choose({"question": question, "book": book["titles"].get("1", "")},
                          "Which chapter of the book's table of contents would contain the answer to the question?",
                          chapters)
    top = sorted((k for k in ch_probs if k != "none"), key=lambda k: -ch_probs[k])[:beam]

    def expand(ck):
        ch = ck[1:]
        members = by_chapter[ch]
        if members == [ch]:  # the chapter is itself a leaf
            return [(ch_probs[ck], ch)]
        opts = {f"s{i}": f"{path_title(book, m)}: {' '.join(book['leaves'][book['leaf_idx'][m]]['text'].split()[:50])}"
                for i, m in enumerate(members[:254])}
        probs = jev_choose({"question": question, "chapter": book["titles"].get(ch, "")},
                           "Which section of this chapter would contain the answer to the question?", opts)
        return [(float(np.sqrt(ch_probs[ck] * p)), members[int(k[1:])]) for k, p in probs.items() if k != "none"]

    paths = sorted((p for group in pool_map(expand, top, workers=beam) for p in group), reverse=True)
    return [book["leaf_idx"][lid] for _, lid in paths]


def jev_rank(question, leaf_ids, best_chunk):
    scores = pool_map(lambda li: jev_pair_score(question, best_chunk[li]), leaf_ids, workers=6)
    order = sorted(range(len(leaf_ids)), key=lambda i: -scores[i])
    return [leaf_ids[i] for i in order], max(scores) if scores else 0.0


def dedupe(seq):
    return list(dict.fromkeys(seq))


def retrieve_all(q, book, index, stair_leaf):
    bm25, hybrid, best_chunk, dense = index.query(q["query"])
    toc = jev_toc_route(book, q["query"])
    stair = [book["leaf_idx"][stair_leaf]] if stair_leaf in book["leaf_idx"] else []
    cands = dedupe(stair + toc[:3] + hybrid[:10])
    cands_nostair = dedupe(toc[:3] + hybrid[:10])
    jr, _ = jev_rank(q["query"], hybrid[:10], best_chunk)
    cj, top_noul = jev_rank(q["query"], cands, best_chunk)
    cnj, _ = jev_rank(q["query"], cands_nostair, best_chunk)
    rankings = {
        "bm25": bm25, "hybrid": hybrid, "stair": stair, "jev_toc": toc, "jev_rerank": jr,
        "combined_ce": index.cross_encode(q["query"], cands, best_chunk),
        "combined_jev": cj, "combined_nostair_jev": cnj,
    }
    return rankings, best_chunk, dense, top_noul


def passages_for(book, index, leaf_ids, dense, per_leaf=4):
    """Top chunks (by similarity to the question) of each retrieved section, kept in reading order."""
    out = []
    for li in leaf_ids:
        cis = np.flatnonzero(index.chunk_leaf == li)
        best = sorted(cis[np.argsort(-dense[cis])[:per_leaf]])
        out.append(f"[{path_title(book, book['leaves'][li]['leaf_id'])}]\n" + "\n".join(book["chunks"][c][1] for c in best))
    return out


def judge(question, gold, answer):
    prompt = (
        "You grade answers from a document Q&A system.\n"
        f"Question: {question}\n\nSource passage the question was written from:\n{gold}\n\nSystem answer: {answer}\n\n"
        "Is the system answer correct? Its main claim must match what the source passage says. It may be shorter "
        "than an ideal answer, and extra detail is fine unless it contradicts the source or gets facts wrong.\n"
        'Reply with only JSON: {"verdict": "correct"} or {"verdict": "incorrect"}'
    )
    return gemini_json(prompt, JUDGE_MODEL, fallback={"verdict": "unparsed"})["verdict"]


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="1,2")
    ap.add_argument("--n-answerable", type=int, default=150)
    ap.add_argument("--n-unanswerable", type=int, default=50)
    ap.add_argument("--limit", type=int, default=0, help="stage 1: only the first N questions (smoke test)")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    args = ap.parse_args()

    from sentence_transformers import CrossEncoder, SentenceTransformer
    embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
    reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    books = load_books()
    indexes = {b: BookIndex(b, books[b], embedder, reranker) for b in books}
    sample = [q for q in json.loads((DATA / "stair_eval_sample.json").read_text()) if q["leaf_id"]]
    if args.limit:
        sample = sample[: args.limit]
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"{len(books)} books, {sum(len(b['leaves']) for b in books.values())} sections, "
          f"{sum(len(b['chunks']) for b in books.values())} chunks; {len(sample)} labelled questions")

    retrieved = {}
    if "1" in args.stage:
        hits = defaultdict(Counter)
        def run(q):
            return retrieve_all(q, books[q["book_id"]], indexes[q["book_id"]], q["stair_pred"])

        with open(OUT / "retrieval_per_question.jsonl", "w") as f, ThreadPoolExecutor(3) as ex:
            for i, (q, result) in enumerate(zip(sample, ex.map(run, sample)), 1):
                book = books[q["book_id"]]
                rankings, best_chunk, dense, top_noul = result
                gold = book["leaf_idx"][q["leaf_id"]]
                retrieved[q["paragraph_id"]] = (rankings, dense)
                row = {"book": q["book_id"], "query": q["query"], "gold": q["leaf_id"], "top_noul": top_noul}
                for name, r in rankings.items():
                    hits[name]["r1"] += r[:1] == [gold]
                    hits[name]["r3"] += gold in r[:3]
                    row[name] = [book["leaves"][li]["leaf_id"] for li in r[:3]]
                f.write(json.dumps(row) + "\n")
                if i % 25 == 0 or i == len(sample):
                    print(f"  stage 1: {i}/{len(sample)}", flush=True)
        n = len(sample)
        lines = ["| method | Recall@1 | Recall@3 |", "|---|---|---|"]
        for name in hits:
            lines.append(f"| {name} | {100 * hits[name]['r1'] / n:.1f}% | {100 * hits[name]['r3'] / n:.1f}% |")
        stage1 = f"## Stage 1: retrieval ({n} questions, 6 books)\n\n" + "\n".join(lines)
        (OUT / "stage1.md").write_text(stage1 + "\n")
        print("\n" + stage1)

    if "2" in args.stage:
        rng = random.Random(7)
        per_book = defaultdict(list)
        for q in sample:
            per_book[q["book_id"]].append(q)
        answerable = [q for b in sorted(per_book) for q in rng.sample(per_book[b], min(len(per_book[b]),
                                                                                         args.n_answerable // len(per_book)))]
        used = {q["paragraph_id"] for q in sample}
        pool = []  # unanswerable: another book's test question, asked against a same-domain book
        for gen in DATA.glob("gen/*/*/questions.jsonl"):
            for l in open(gen):
                r = json.loads(l)
                if r["split"] == "test" and r["leaf_id"] and r["paragraph_id"] not in used:
                    pool.append(r)
        unanswerable = []
        for r in rng.sample(pool, len(pool)):
            same = [b for b in books if books[b]["domain"] == books[r["book_id"]]["domain"] and b != r["book_id"]]
            unanswerable.append({**r, "target_book": rng.choice(same)})
            if len(unanswerable) == args.n_unanswerable:
                break

        def answer_row(q):
            is_ans = "target_book" not in q
            bid = q["book_id"] if is_ans else q["target_book"]
            book, index = books[bid], indexes[bid]
            if is_ans and q["paragraph_id"] in retrieved:
                rankings, dense = retrieved[q["paragraph_id"]]
            else:
                rankings, _, dense, _ = retrieve_all(q, book, index, q.get("stair_pred") if is_ans else None)
            row = {"book": bid, "query": q["query"], "answerable": is_ans, "gold": q["leaf_id"] if is_ans else None}
            for name in ("hybrid", "combined_jev"):
                top = rankings[name][:3]
                ans, why, quote = answer_from(passages_for(book, index, top, dense), {"question": q["query"]},
                                              args.model, style="brief")
                verdict = None
                if ans != "NOT_FOUND":
                    verdict = (judge(q["query"], gold_context(book, q["paragraph_id"]), ans) if is_ans
                               else "answered_unanswerable")
                row[name] = {"answer": ans, "why": why, "quote": quote, "verdict": verdict,
                             "top3": [book["leaves"][li]["leaf_id"] for li in top]}
            return row

        counts = defaultdict(Counter)
        queue = answerable + unanswerable
        with open(OUT / "answers_per_question.jsonl", "w") as f, ThreadPoolExecutor(3) as ex:
            for i, row in enumerate(ex.map(answer_row, queue), 1):
                for name in ("hybrid", "combined_jev"):
                    v, c = row[name], counts[name]
                    c["n"] += 1
                    if row["answerable"]:
                        c["ans_n"] += 1
                        c["gold_in_top3"] += row["gold"] in v["top3"]
                        c["correct" if v["verdict"] == "correct" else
                          "missed" if v["answer"] == "NOT_FOUND" else "halluc"] += 1
                    else:
                        c["refused" if v["answer"] == "NOT_FOUND" else "halluc"] += 1
                        c["correct"] += v["answer"] == "NOT_FOUND"
                f.write(json.dumps(row) + "\n")
                if i % 25 == 0:
                    print(f"  stage 2: {i}/{len(queue)}", flush=True)

        lines = ["| pipeline | correct | hallucinated | wrongly said not found | unanswerable refused | gold section in top 3 |",
                 "|---|---|---|---|---|---|"]
        for name, c in counts.items():
            n, an, un = c["n"], c["ans_n"], c["n"] - c["ans_n"]
            lines.append(f"| {name} | {100 * c['correct'] / n:.1f}% | {100 * c['halluc'] / n:.1f}% | "
                         f"{100 * c['missed'] / n:.1f}% | {100 * c['refused'] / max(1, un):.1f}% | "
                         f"{100 * c['gold_in_top3'] / max(1, an):.1f}% |")
        stage2 = (f"## Stage 2: answers ({len(answerable)} answerable + {len(unanswerable)} unanswerable)\n\n"
                  + "\n".join(lines))
        (OUT / "stage2.md").write_text(stage2 + "\n")
        print("\n" + stage2)


if __name__ == "__main__":
    main()
