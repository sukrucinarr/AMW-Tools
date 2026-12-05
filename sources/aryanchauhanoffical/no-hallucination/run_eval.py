"""Does Jev reduce RAG hallucination? Baseline hybrid RAG vs. three Jev variants on SQuAD 2.0.

Variants
  baseline    BM25 + embeddings -> cross-encoder rerank -> top 3 -> LLM answers with a verbatim quote
  jev_gate    baseline, but Jev first decides "do these passages contain the answer?"; below threshold -> NOT_FOUND
  jev_rerank  Jev picks among the top-20 hybrid candidates; fused with the cross-encoder ranking -> top 3 -> LLM
  jev_route   Aryan's original design: Jev picks the article, then the section(s) inside it -> LLM

Every answer must quote its source; a quote that isn't in the retrieved text counts as NOT_FOUND.
All API calls are cached in .cache/, so re-runs are free and an interrupted run resumes.
"""

import argparse
import hashlib
import json
import os
import random
import re
import string
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import requests
from dotenv import load_dotenv
from rank_bm25 import BM25Okapi
from rapidfuzz import fuzz

ROOT = Path(__file__).parent
CACHE = ROOT / ".cache"
RESULTS = ROOT / "results"
load_dotenv(ROOT / ".env")

GATE_THRESHOLDS = [0.3, 0.5, 0.7]
ROUTE_CONFIDENT = 0.7  # jev_route: take 1 section above this confidence, else top 3
TOP_K = 3


class QuotaExhausted(Exception):
    pass


# ---------- caching ----------

def cached(kind, payload, fn):
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]
    path = CACHE / kind / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())
    result = fn()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result))
    return result


# ---------- data ----------

def load_squad(n, unanswerable_frac, seed):
    raw = json.loads((ROOT / "data" / "dev-v2.0.json").read_text())["data"]
    sections, answerable, unanswerable = [], [], []
    for a_idx, art in enumerate(raw):
        for para in art["paragraphs"]:
            sid = f"s{len(sections)}"
            sections.append({"id": sid, "article": a_idx, "title": art["title"].replace("_", " "), "text": para["context"]})
            for qa in para["qas"]:
                q = {"id": qa["id"], "question": qa["question"], "gold_sid": sid,
                     "answers": list({a["text"] for a in qa["answers"]})}
                (unanswerable if qa.get("is_impossible") else answerable).append(q)
    rng = random.Random(seed)
    n_un = round(n * unanswerable_frac)
    questions = rng.sample(answerable, n - n_un) + rng.sample(unanswerable, n_un)
    rng.shuffle(questions)
    titles = [art["title"].replace("_", " ") for art in raw]
    return sections, questions, titles


# ---------- retrieval ----------

def tokenize(text):
    return re.findall(r"\w+", text.lower())


class HybridRetriever:
    def __init__(self, sections):
        from sentence_transformers import CrossEncoder, SentenceTransformer

        self.sections = sections
        self.bm25 = BM25Okapi([tokenize(s["text"]) for s in sections])
        self.embedder = SentenceTransformer("BAAI/bge-small-en-v1.5")
        emb_path = CACHE / f"emb_{len(sections)}.npy"
        if emb_path.exists():
            self.emb = np.load(emb_path)
        else:
            self.emb = self.embedder.encode([s["text"] for s in sections], normalize_embeddings=True,
                                            batch_size=32, show_progress_bar=True)
            CACHE.mkdir(exist_ok=True)
            np.save(emb_path, self.emb)
        self.reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

    def candidates(self, question, n=20):
        """Reciprocal-rank fusion of BM25 and embeddings, then cross-encoder rerank."""
        bm = np.argsort(-self.bm25.get_scores(tokenize(question)))[:50]
        q = self.embedder.encode("Represent this sentence for searching relevant passages: " + question,
                                 normalize_embeddings=True)
        dense = np.argsort(-(self.emb @ q))[:50]
        rrf = Counter()
        for ranking in (bm, dense):
            for rank, idx in enumerate(ranking):
                rrf[int(idx)] += 1 / (60 + rank)
        pool = [i for i, _ in rrf.most_common(n)]
        scores = self.reranker.predict([(question, self.sections[i]["text"]) for i in pool])
        return [pool[i] for i in np.argsort(-scores)]


# ---------- Jev ----------

def jev(state, questions):
    payload = {"model": "jev-latest", "state": state, "questions": questions}

    def call():
        for attempt in range(6):
            try:
                r = requests.post("https://api.typesafe.ai/v1/systemone", json=payload, timeout=60,
                                  headers={"Authorization": f"Bearer {os.environ['TYPESAFE_API_KEY']}"})
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"Jev failed after retries: {r.status_code} {r.text[:200]}")

    return cached("jev", payload, call)


def jev_answerable(question, passages):
    resp = jev({"question": question, "passages": passages}, {"answerable": {
        "type": "noul",
        "instructions": "Do the passages explicitly contain the answer to the question?",
        "criteria": {
            "true": "At least one passage directly states the fact the question asks for.",
            "false": "No passage states it. The passages may discuss the same topic but not this exact fact, "
                     "or they describe a different entity, date, quantity or event than the question asks about.",
        },
    }})
    return resp["answers"]["answerable"]["noul"], resp.get("model")


def jev_choose(state, instructions, options):
    """options: {key: description}; a 'none' option is always added. Returns {key: probability}."""
    criteria = dict(options)
    criteria["none"] = "None of the options is relevant."
    resp = jev(state, {"pick": {"type": "choice", "instructions": instructions, "criteria": criteria}})
    return resp["answers"]["pick"]["probabilities"]


# ---------- LLM (Gemini) ----------

_last_llm_call = [0.0]


ANSWER_STYLES = {
    "span": "Otherwise return the shortest answer span, and a quote copied VERBATIM from a passage that contains it.",
    "brief": "Otherwise return a brief answer (one or two sentences), and a quote copied VERBATIM from a passage that supports it.",
}


def llm_answer(question, passages, model, style="span"):
    prompt = (
        "Answer the question using ONLY the passages below. Do not use outside knowledge.\n"
        'If the passages do not state the answer, return {"answer": "NOT_FOUND", "quote": ""}.\n'
        + ANSWER_STYLES[style] + "\n\n"
        + "\n\n".join(f"[Passage {i + 1}]\n{p}" for i, p in enumerate(passages))
        + f"\n\nQuestion: {question}\n\n"
        'Reply with only a JSON object: {"answer": "...", "quote": "..."}'
    )
    return gemini_json(prompt, model, fallback={"answer": "NOT_FOUND", "quote": ""})


def gemini_json(prompt, model, fallback):
    """One cached Gemini call that must return a JSON object; `fallback` (+ parse_error) if it doesn't."""
    payload = {"model": model, "prompt": prompt}

    def call():
        # New Gemini keys must use the Interactions API; generateContent returns 404 for them.
        body = {"model": model, "input": prompt}
        url = "https://generativelanguage.googleapis.com/v1beta/interactions"
        min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "4.5"))  # stay under free-tier RPM
        for attempt in range(8):
            wait = _last_llm_call[0] + min_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            _last_llm_call[0] = time.time()
            try:
                r = requests.post(url, json=body, timeout=90, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            except requests.RequestException:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 429:
                msg = r.text
                if "PerDay" in msg or "per day" in msg.lower():
                    raise QuotaExhausted(msg[:300])
                m = re.search(r'"retryDelay":\s*"(\d+)', msg)
                time.sleep(int(m.group(1)) + 1 if m else 15 * (attempt + 1))
                continue
            if r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            text = "".join(part.get("text", "") for step in r.json().get("steps", [])
                           if step.get("type") == "model_output" for part in step.get("content", []))
            match = re.search(r"\{.*\}", text, re.S)
            try:
                return json.loads(match.group(0))
            except (AttributeError, json.JSONDecodeError):
                return {**fallback, "parse_error": text[:200]}
        raise RuntimeError(f"Gemini failed after retries: {r.status_code} {r.text[:200]}")

    return cached("llm", payload, call)


# ---------- grounding + grading ----------

def norm_ws(s):
    return re.sub(r"\s+", " ", s.replace("“", '"').replace("”", '"').replace("’", "'")).strip().lower()


def grounded(result, passages, answer_in_quote=True):
    """Answer counts only if its quote really is in the passages and contains the answer."""
    answer, quote = result.get("answer", ""), result.get("quote", "")
    if not quote.strip():
        return False
    q = norm_ws(quote)
    in_passage = any(q in norm_ws(p) or fuzz.partial_ratio(q, norm_ws(p)) >= 90 for p in passages)
    if not answer_in_quote:  # open-ended answers are summaries; only the quote must be verbatim
        return in_passage
    return in_passage and (norm_ws(answer) in q or fuzz.partial_ratio(norm_ws(answer), q) >= 90)


def squad_norm(s):
    s = "".join(ch for ch in s.lower() if ch not in set(string.punctuation))
    return " ".join(re.sub(r"\b(a|an|the)\b", " ", s).split())


def is_correct(pred, golds):
    p = squad_norm(pred)
    for g in map(squad_norm, golds):
        if g and g in p:
            return True
        common = Counter(p.split()) & Counter(g.split())
        same = sum(common.values())
        if same and 2 * same / (len(p.split()) + len(g.split())) >= 0.5:
            return True
    return False


def answer_from(passages, q, model, style="span"):
    """Returns (answer, why, quote)."""
    if not passages:
        return "NOT_FOUND", "no_passages", ""
    res = llm_answer(q["question"], passages, model, style)
    if res.get("answer", "").strip().upper() == "NOT_FOUND":
        return "NOT_FOUND", "llm_abstained", ""
    if not grounded(res, passages, answer_in_quote=(style == "span")):
        return "NOT_FOUND", "quote_check_failed", ""
    return res["answer"], "answered", res["quote"]


# ---------- variants following TypeSafe cookbooks (docs.typesafe.ai/cookbooks/*) ----------

def jev_pair_score(question, passage):
    """rerank_typesafe cookbook: one Noul per query-candidate pair."""
    resp = jev({"question": question, "passage": passage}, {"answers": {
        "type": "noul",
        "instructions": "Does this passage answer the question?",
        "criteria": {
            "true": "The passage directly states the fact the question asks for.",
            "false": "The passage is only on a related topic, or it describes a different entity, "
                     "date, quantity or event than the question asks about.",
        },
    }})
    return resp["answers"]["answers"]["noul"]


def jev_citation(claim, section):
    """citation_check cookbook: how does the quoted section relate to the claim?"""
    resp = jev({"claim": claim, "section": section}, {"relation": {
        "type": "choice",
        "instructions": "How does the section relate to the claim?",
        "criteria": {
            "supports": "The section states the claim or directly implies that it is true",
            "contradicts": "The section states the opposite of the claim or implies it is false",
            "says_nothing": "The section does not address what the claim asserts, either way",
        },
    }})
    a = resp["answers"]["relation"]
    return a["choice"], a["confidence"]


def pool_map(fn, items, workers=8):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(workers) as ex:  # Jev rate-limits around ~24 concurrent requests
        return list(ex.map(fn, items))


# ---------- variants ----------

def run_question(q, variants, retriever, sections, titles, model):
    out = {"id": q["id"], "question": q["question"], "answerable": bool(q["answers"]), "golds": q["answers"], "variants": {}}
    t0 = time.time()
    cands = retriever.candidates(q["question"])
    base_ids = cands[:TOP_K]
    base_passages = [sections[i]["text"] for i in base_ids]
    base_answer, base_why, base_quote = answer_from(base_passages, q, model)
    hybrid_ms = (time.time() - t0) * 1000

    def record(name, ids, answer, why, extra_ms=0.0, **extra):
        out["variants"][name] = {"retrieved": [sections[i]["id"] for i in ids], "answer": answer, "why": why,
                                 "overhead_ms": round(extra_ms), **extra}

    if "baseline" in variants:
        record("baseline", base_ids, base_answer, base_why, hybrid_ms)

    if "jev_gate" in variants:
        t = time.time()
        p, jev_model = jev_answerable(q["question"], base_passages)
        ms = (time.time() - t) * 1000
        for th in GATE_THRESHOLDS:
            ans, why = (base_answer, base_why) if p >= th else ("NOT_FOUND", "jev_gate")
            record(f"jev_gate@{th}", base_ids, ans, why, ms, jev_p=p, jev_model=jev_model)

    if "jev_rerank" in variants:
        t = time.time()
        opts = {f"p{rank}": sections[i]["text"] for rank, i in enumerate(cands)}
        probs = jev_choose({"question": q["question"]}, "Which passage directly answers the question?", opts)
        jev_order = sorted(range(len(cands)), key=lambda r: -probs.get(f"p{r}", 0))
        fused = Counter()
        for ranking in (list(range(len(cands))), jev_order):
            for pos, r in enumerate(ranking):
                fused[r] += 1 / (60 + pos)
        ids = [cands[r] for r, _ in fused.most_common(TOP_K)]
        ms = (time.time() - t) * 1000
        ans, why, _ = answer_from([sections[i]["text"] for i in ids], q, model)
        record("jev_rerank", ids, ans, why, ms, jev_none=probs.get("none"))

    if "jev_rerank_noul" in variants:
        t = time.time()
        nouls = pool_map(lambda i: jev_pair_score(q["question"], sections[i]["text"]), cands)
        order = sorted(range(len(cands)), key=lambda r: -nouls[r])
        ids = [cands[r] for r in order[:TOP_K]]
        ms = (time.time() - t) * 1000
        ans, why, _ = answer_from([sections[i]["text"] for i in ids], q, model)
        record("jev_rerank_noul", ids, ans, why, ms, max_noul=nouls[order[0]])

    if "jev_cite" in variants:
        t = time.time()
        verdict, conf = None, None
        if base_answer != "NOT_FOUND":
            qn = norm_ws(base_quote)
            section = max(base_passages, key=lambda p: fuzz.partial_ratio(qn, norm_ws(p)))
            verdict, conf = jev_citation(f'The answer to the question "{q["question"]}" is "{base_answer}".', section)
        ms = (time.time() - t) * 1000
        for label, th in (("0.8", 0.8), ("any", 0.0)):
            keep = base_answer != "NOT_FOUND" and verdict == "supports" and conf >= th
            ans, why = (base_answer, base_why) if keep or base_answer == "NOT_FOUND" else ("NOT_FOUND", f"jev_cite_{verdict}")
            record(f"jev_cite@{label}", base_ids, ans, why, ms, verdict=verdict, confidence=conf)

    if "jev_route" in variants:
        t = time.time()
        art_probs = jev_choose({"question": q["question"]}, "Which Wikipedia article would contain the answer to the question?",
                               {f"a{i}": title for i, title in enumerate(titles)})
        best_art = max(art_probs, key=art_probs.get)
        ids, why_route = [], "routed"
        if best_art == "none":
            why_route = "jev_route_none_article"
        else:
            a_idx = int(best_art[1:])
            in_art = [i for i, s in enumerate(sections) if s["article"] == a_idx]
            sec_probs = jev_choose({"question": q["question"], "article": titles[a_idx]},
                                   "Which section directly answers the question?",
                                   {sections[i]["id"]: sections[i]["text"] for i in in_art})
            ranked = sorted((k for k in sec_probs if k != "none"), key=lambda k: -sec_probs[k])
            if max(sec_probs, key=sec_probs.get) == "none":
                why_route = "jev_route_none_section"
            else:
                take = 1 if sec_probs[ranked[0]] >= ROUTE_CONFIDENT else TOP_K
                ids = [int(k[1:]) for k in ranked[:take]]
        ms = (time.time() - t) * 1000
        ans, why, _ = answer_from([sections[i]["text"] for i in ids], q, model) if ids else ("NOT_FOUND", why_route, "")
        record("jev_route", ids, ans, why, ms)

    if "jev_route_beam" in variants:
        # hierarchical_classification cookbook: keep the top BEAM articles open, score each path by the
        # geometric mean of its edge probabilities, so one early mistake can be recovered.
        BEAM = 3
        t = time.time()
        art_probs = jev_choose({"question": q["question"]}, "Which Wikipedia article would contain the answer to the question?",
                               {f"a{i}": title for i, title in enumerate(titles)})
        top_arts = sorted((k for k in art_probs if k != "none"), key=lambda k: -art_probs[k])[:BEAM]

        def expand(art_key):
            a_idx = int(art_key[1:])
            in_art = [i for i, s in enumerate(sections) if s["article"] == a_idx]
            probs = jev_choose({"question": q["question"], "article": titles[a_idx]},
                               "Which section directly answers the question?",
                               {sections[i]["id"]: sections[i]["text"] for i in in_art})
            return [(float(np.sqrt(art_probs[art_key] * p)), int(k[1:])) for k, p in probs.items() if k != "none"]

        paths = sorted((p for group in pool_map(expand, top_arts, workers=BEAM) for p in group), reverse=True)
        take = 1 if paths and paths[0][0] >= ROUTE_CONFIDENT else TOP_K
        ids = [i for _, i in paths[:take]]
        ms = (time.time() - t) * 1000
        ans, why, _ = answer_from([sections[i]["text"] for i in ids], q, model)
        record("jev_route_beam", ids, ans, why, ms, top_path=paths[0][0] if paths else None)

    return out


# ---------- scoring ----------

def summarize(rows, gold_sid):
    names = sorted({v for r in rows for v in r["variants"]}, key=lambda n: (not n.startswith("baseline"), n))
    table = []
    for name in names:
        c = Counter()
        overhead = []
        for r in rows:
            v = r["variants"].get(name)
            if not v:
                continue
            c["n"] += 1
            overhead.append(v["overhead_ms"])
            abstained = v["answer"] == "NOT_FOUND"
            if r["answerable"]:
                c["ans_n"] += 1
                c["recall"] += gold_sid[r["id"]] in v["retrieved"]
                if abstained:
                    c["missed"] += 1
                elif is_correct(v["answer"], r["golds"]):
                    c["correct"] += 1
                else:
                    c["halluc"] += 1
            else:
                if abstained:
                    c["correct"] += 1
                    c["refused_ok"] += 1
                else:
                    c["halluc"] += 1
        n = c["n"] or 1
        table.append({
            "variant": name, "n": c["n"],
            "correct %": 100 * c["correct"] / n,
            "hallucinated %": 100 * c["halluc"] / n,
            "missed (said NOT_FOUND but answer existed) %": 100 * c["missed"] / n,
            "unanswerable correctly refused %": 100 * c["refused_ok"] / max(1, c["n"] - c["ans_n"]),
            "right section retrieved %": 100 * c["recall"] / max(1, c["ans_n"]),
            "median overhead ms": float(np.median(overhead)) if overhead else 0,
        })
    return table


def to_markdown(table, meta):
    cols = list(table[0].keys())
    lines = [f"# Results ({meta})", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in table:
        lines.append("| " + " | ".join(f"{v:.1f}" if isinstance(v, float) else str(v) for v in row.values()) + " |")
    lines += ["", "- **hallucinated** = gave an answer that is wrong, or answered an unanswerable question (lower is better)",
              "- **missed** = said NOT_FOUND when the answer was available (the cost of being cautious)",
              "- **median overhead ms** = retrieval + Jev time before the LLM (baseline row includes its LLM call)"]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=150, help="number of questions")
    ap.add_argument("--unanswerable-frac", type=float, default=1 / 3)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--variants",
                    default="baseline,jev_gate,jev_cite,jev_rerank,jev_rerank_noul,jev_route,jev_route_beam")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    args = ap.parse_args()
    variants = set(args.variants.split(","))
    if any(v.startswith("jev") for v in variants) and not os.environ.get("TYPESAFE_API_KEY"):
        sys.exit("TYPESAFE_API_KEY missing in .env (or run with --variants baseline)")

    sections, questions, titles = load_squad(args.n, args.unanswerable_frac, args.seed)
    print(f"{len(sections)} sections in {len(titles)} articles; {len(questions)} questions "
          f"({sum(not q['answers'] for q in questions)} unanswerable)")
    retriever = HybridRetriever(sections)

    rows = []
    RESULTS.mkdir(exist_ok=True)
    try:
        for i, q in enumerate(questions, 1):
            rows.append(run_question(q, variants, retriever, sections, titles, args.model))
            if i % 10 == 0 or i == len(questions):
                print(f"  {i}/{len(questions)} done", flush=True)
    except QuotaExhausted as e:
        print(f"\nGemini daily quota reached after {len(rows)} questions. Results so far are below; "
              f"re-run tomorrow and cached answers are reused.\n{e}")

    if not rows:
        return
    with open(RESULTS / "per_question.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    gold_sid = {q["id"]: q["gold_sid"] for q in questions}
    md = to_markdown(summarize(rows, gold_sid), f"{len(rows)} SQuAD 2.0 questions, LLM={args.model}")
    (RESULTS / "summary.md").write_text(md + "\n")
    print("\n" + md)


if __name__ == "__main__":
    main()
