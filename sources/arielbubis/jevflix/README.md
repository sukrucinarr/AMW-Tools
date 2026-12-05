# Jevflix

*Jev picks, you watch.* A hybrid movie recommender: fast semantic + keyword search narrows 4,800 films to a shortlist, then [TypeSafe Jev](https://typesafe.ai) reads your constraints and picks the one film that fits — with a confidence score that decides whether to answer instantly or ask a follow-up.

```
user request  (free text  |  "films I like" + optional note)
   │
   ├─► Stage 1  Hybrid retrieval           FAISS dense k-NN + Okapi BM25, fused with RRF      ~15 ms
   │            (runs in parallel with ↓)
   ├─► Stage 2a Constraint parse (Jev)     runtime bucket · avoid-graphic · request-specific  ~300 ms
   │
   ├─► Stage 2b Hard filter (code)         runtime · graphic content · genres · min rating
   │
   ├─► Stage 3  Decision (Jev Choice)      one Choice over ≤250 candidates → probs + confidence ~350 ms
   │
   └─► Stage 4  Gate
                conf ≥ threshold ──► fast path: explanation for the winner
                conf <  threshold ──► System 2: LLM reasons over top-5 → recommend or ask one question
                no match          ──► "nothing fits, relax a constraint?"
```

## Contents

- [Quick start](#quick-start)
- [Demo UI](#demo-ui)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [Pipeline details](#pipeline-details)
  - [Stage 1: hybrid retrieval](#stage-1-hybrid-retrieval)
  - [Stage 2–3: TypeSafe Jev](#stage-23-typesafe-jev)
  - [Stage 4: gate and fallback](#stage-4-gate-and-fallback)
  - [Taste-profile mode](#taste-profile-mode-films-i-like)
- [Evaluation](#evaluation)
  - [Query sets](#query-sets)
  - [Results](#results)
  - [What moved the numbers](#what-moved-the-numbers)
  - [Remaining misses](#remaining-misses)
  - [Reproducing](#reproducing)
- [Tests](#tests)
- [Known limitations](#known-limitations)
- [Tech stack](#tech-stack)

---

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env            # set TYPESAFE_API_KEY (required); ANTHROPIC_API_KEY optional

python main.py "fast-paced sci-fi heist under 120 minutes, nothing too gory"
python main.py --no-llm "..."   # template explanations, no LLM key needed
python main.py --json "..."     # full structured Recommendation as JSON
python main.py --rebuild-index  # force re-embedding
```

First run embeds the catalog (~1 min on CPU) and caches it in `artifacts/`. The cache is keyed on a SHA-1 of the embedding texts plus the embedder class, so changing the text template or the model triggers a rebuild automatically.

**Dataset (not committed, ~45 MB):** download [TMDB 5000 Movie Dataset](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata/data?select=tmdb_5000_credits.csv) from Kaggle and drop `tmdb_5000_movies.csv` and `tmdb_5000_credits.csv` into `dateset/`. Tests that need the catalog skip until the files are present.

## Demo UI

```bash
streamlit run app.py
```

Local one-shot page (`http://localhost:8501`): one request in, one result card out, no chat history.

- **Describe it** — text box + **Recommend** button; example prompts always visible below, and clicking one fills the box and runs it.
- **Films I like** — searchable picker (up to 8 titles, popular first), optional note ("something lighter"), one **Recommend** button. No free text required, no examples.
- **Criteria (optional)** — collapsed expander with length, rating, genres (any of), and a no-gore toggle. Explicit criteria override anything inferred from the text. Active criteria show as a caption while collapsed.
- **How it works** — expander under the title with the technical description and headline eval numbers (values read from settings).
- Each answer: confidence badge (Confident pick / Best fit / Needs a bit more / No match), title card, explanation, and a **Runners-up & decision trace** expander with Jev's top-5 probabilities, constraints applied, funnel counts and per-stage latency.

Needs `TYPESAFE_API_KEY`. Uses LLM explanations only if `ANTHROPIC_API_KEY` is set, otherwise template text; the UI never mentions either.

## Configuration

All settings come from `.env` (loaded by `python-dotenv`), see `.env.example`. **`.env` is not updated when `.env.example` changes** — if a default moves, copy it over by hand.

| variable | default | meaning |
|---|---|---|
| `TYPESAFE_API_KEY` | — | required; bearer token for `api.typesafe.ai` |
| `TYPESAFE_BASE_URL` | `https://api.typesafe.ai` | |
| `JEV_MODEL` | `jev-latest` | |
| `ANTHROPIC_API_KEY` | — | optional; enables LLM explanations and System 2 reasoning |
| `LLM_MODEL` | `claude-opus-5` | |
| `MOVIES_CSV` / `CREDITS_CSV` | `dateset/…` | |
| `INDEX_DIR` | `artifacts` | FAISS index, embeddings, movie JSON, cache fingerprint |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | any SentenceTransformers model |
| `RETRIEVAL_MODE` | `hybrid` | `hybrid` \| `dense` \| `bm25` |
| `RETRIEVAL_K` | `200` | candidates passed to Jev (hard API cap 255, we cap at 250) |
| `CONFIDENCE_THRESHOLD` | `0.65` | fast-path gate for free-text requests |

Code-level knobs (constructor args on `AgentController`): `taste_confidence_threshold=0.30`, `max_options=250`, `shortlist_size=5`.

## Project layout

```
main.py                     CLI entry; build_controller() wires everything from settings
app.py                      Streamlit demo UI
evaluate.py                 with-Jev vs without-Jev evaluation runner
analyze.py                  threshold sweep + miss breakdown over an evaluate.py results file
movie_rec/
  config.py                 Settings (pydantic) from env
  data_loader.py            CSV merge, JSON column parsing, Movie model, embedding text
  vector_index.py           SentenceTransformer/hashing embedders, FAISS, BM25, RRF, MovieVectorIndex
  jev_client.py             TypeSafe Jev schemas (Choice/Noul/Score), payload builders, HTTP client
  agent_controller.py       orchestration, constraints, gate, taste-profile mode
  llm_generator.py          ClaudeGenerator (explanations + System 2) and TemplateGenerator (no-LLM)
  evaluate.py               query-set generation, baselines, metrics
tests/                      54 offline tests (mocked Jev, hashing embedder, template generator)
eval/                       query sets and results (see Evaluation)
artifacts/                  cached index (gitignored)
```

## Pipeline details

### Data preparation (`data_loader.py`)

Movies and credits are merged on `id`/`movie_id`. Stringified JSON columns are parsed: all `genres`, first 10 `keywords`, top-3 `cast`, and the first crew entry with `job == "Director"`. Missing overviews, runtimes and dates are tolerated. Each film becomes one string:

```
Title: {title}. Genres: {genres}. Summary: {overview} Keywords: {keywords}. Starring: {top_cast}. Directed by {director}. Released {year}.
```

### Stage 1: hybrid retrieval

`MovieVectorIndex` (`vector_index.py`) holds two indexes over the same texts:

- **Dense** — `all-MiniLM-L6-v2` embeddings, L2-normalised, in `faiss.IndexFlatIP` (exact cosine). Catches paraphrase and semantic matches.
- **Sparse** — Okapi BM25 (own implementation, inverted index, `k1=1.5, b=0.75`, small stopword list). Catches exact nouns the embedder blurs ("zip line", "red hair"). Builds in <1 s and is never persisted.

`retrieve_top_k(query, k, mode)` fetches top-k from each and merges with **Reciprocal Rank Fusion** (`score = Σ 1/(60+rank)`), so no score normalisation is needed. `mode` can force `dense` or `bm25` for ablation.

`retrieve_similar_to(seed_ids, k, extra_text)` is the item-to-item variant used by taste mode: dense query = centroid of the seed embeddings (plus 0.5× the note's embedding if given); BM25 query = seeds' genres + keywords + note; seeds are excluded from results.

### Stage 2–3: TypeSafe Jev

Jev is a "System One" model: it answers typed questions about a `state` with calibrated probabilities in a single forward pass, no generation. Wire format (`jev_client.py`, docs at `docs.typesafe.ai`):

```
POST https://api.typesafe.ai/v1/systemone
Authorization: Bearer <TYPESAFE_API_KEY>
{ "model": "jev-latest",
  "state": {...},
  "questions": {
    "<key>": {"type": "choice", "instructions": "...", "criteria": {"label": "description", ...}},
    "<key>": {"type": "noul",   "instructions": "...", "criteria": {"true": "...", "false": "..."}}
  } }
→ { "answers": { "<key>": {"choice": "label", "confidence": 0.93, "probabilities": {...}}
                 "<key>": {"noul": 0.81} }, "usage": {...} }
```

Two calls per request:

1. **Constraint parse** — state `{user_request}`; questions `max_runtime` (Choice: `under_90_min` / `under_120_min` / `under_150_min` / `no_runtime_limit`), `avoid_graphic_content` (Noul), `request_is_specific` (Noul). Runs concurrently with retrieval. Skipped in taste mode when no note is given. Runtime cap applied only if Jev's confidence ≥ 0.5; graphic aversion if Noul ≥ 0.6.
2. **Recommendation** — state `{user_request, hard_constraints[, user_selected_criteria][, liked_movies]}`; questions `recommendation` (Choice whose options are `movie_<tmdb_id>` labels, each described by title, year, genres, runtime, rating, cast, director, up to 8 keywords and a 220-char overview) and `good_match_exists` (Noul). Options capped at 250 (API limit 255), enforced by a Pydantic validator.

User-selected criteria (`UserConstraints`) override Jev's parse field-by-field; genres and minimum rating are code-only filters. If the hard filter removes every candidate, the unfiltered set is sent so Jev can still weigh in.

Client behaviour: bearer auth, 30 s timeout, exponential backoff on 429/529/5xx (3 retries), no retry on 4xx, typed `JevError`. Responses that omit `type` on answers are tolerated.

### Stage 4: gate and fallback

```
if not good_match_exists and conf < threshold  → status no_match
elif conf ≥ threshold and request_is_specific  → fast path: generator.explain_recommendation(winner)
else                                           → System 2: generator.system2_fallback(top-5)
                                                 → action "recommend" (with movie_id) or "clarify" (one question)
```

`ClaudeGenerator` uses the Anthropic SDK (`claude-opus-5`, adaptive thinking, server-side refusal fallbacks, JSON-schema structured output for System 2). `TemplateGenerator` gives the same interface with no network calls. The threshold never changes which film is picked (always Jev's argmax); it only trades fast-path latency against the risk of confidently recommending a miss.

### Taste-profile mode ("films I like")

`AgentController.recommend_from_likes(liked_ids, extra_text="", user_constraints=None)` reuses `_decide()` with:

- retrieval via `retrieve_similar_to` (seeds excluded);
- Jev state carrying compact descriptions of the liked films (`liked_movies`) and a Choice instruction asking which candidate this person would most enjoy next — match tone, themes and craft, avoid direct sequels/remakes;
- `request_is_specific` forced true;
- its own gate, `taste_confidence_threshold = 0.30`. With several liked films there are many valid answers, so probability mass spreads (Nolan trio → Batman Begins 0.34, Prisoners 0.15, Eternal Sunshine 0.12…). Spread is not doubt; at 0.65 every taste query would fall to "clarify".

## Evaluation

`evaluate.py` runs three systems on the same queries and reports hit@1, hit@5, retrieval recall@k, constraint-violation rate, latency, fast-path share, mean confidence and Jev token usage:

- **A `retrieval_only`** — FAISS/BM25/hybrid top-1, no constraint handling (no Jev).
- **B `retrieval_regex`** — same retrieval + regex runtime/gore parse + hard filter, top-1 (no Jev; strongest cheap baseline).
- **C `retrieval_jev`** — full pipeline with `TemplateGenerator` (no LLM cost).

`analyze.py <results.json>` is offline: threshold sweep (fast-path share vs fast-path precision at each threshold), confidence distributions of hits vs misses, and a miss breakdown into retrieval misses (target not in top-k — Jev cannot help) vs Jev misses (target reachable, not chosen, with its rank in the shortlist).

### Query sets

- **Synthetic** — `eval/queries.jsonl`, 30, seeded. Sample films with ≥300 votes, build a request from two genres + three of the film's own TMDB keywords + a random runtime cap the film satisfies + a random gore-aversion phrase; target = source film. Junk tags (`aftercreditsstinger`, `woman director`, …) are excluded. **Caveat:** the query tokens are literally in the indexed text, so BM25 alone scores 96.7% hit@1 here. That is a leak, not a result. Do not compare retrievers on this set; only compare systems that share the same retriever.
- **Synthetic v2 (distinctive)** — `eval/queries_v2.jsonl`, 30, seeded (`--distinctive`). Same generator, but only keywords that occur in ≤ 20 films are used and any film with a franchise twin in the catalog (same base title: *Scream* / *Scream 3*) is skipped. Removes label ambiguity at the source; still leaks vocabulary.
- **Natural** — `eval/queries_natural.jsonl`, 24, hand-written plot descriptions that avoid the indexed vocabulary ("a cynical guy is stuck reliving the same 24 hours until he becomes a better person"). This is the fair set and the headline.

Both sets are optimistic in absolute terms (each query has exactly one "right" answer by construction). Between-system deltas on identical queries are what matter.

### Results

**Natural queries (24), k=200, threshold 0.65 — headline**

| system | retrieval | recall@200 | hit@1 | hit@5 | violation | fast path | mean conf | mean ms |
|---|---|---|---|---|---|---|---|---|
| A retrieval only | dense | 95.8% | 33.3% | 62.5% | 8.3% | – | – | 11 |
| A retrieval only | bm25 | 87.5% | 41.7% | 58.3% | 16.7% | – | – | 1 |
| A retrieval only | **hybrid** | **100%** | 45.8% | 79.2% | 12.5% | – | – | 14 |
| B retrieval + regex | hybrid | – | 45.8% | 79.2% | 8.3% | – | – | 14 |
| **C retrieval + Jev** | **hybrid** | – | **95.8%** | **95.8%** | **0%** | 96% | 0.96 | 800 |

23/24 correct, 22 of them on the fast path (`eval/natural_kw.json`; identical to the pre-keyword run `eval/natural_hybrid_jev.json`). The one miss (Moon, 97 min) is runtime-bucket quantisation: "short indie sci-fi" mapped to `under_90_min` and the hard filter removed it.

**Synthetic queries (30), k=200, hybrid — Jev vs no-Jev is valid; retriever ablation is not**

| system | Jev sees keywords | hit@1 | soft hit@1 | hit@5 | violation | fast path | mean conf | Jev tokens |
|---|---|---|---|---|---|---|---|---|
| A retrieval only | – | 53.3% | – | 73.3% | 3.3% | – | – | 0 |
| B retrieval + regex | – | 56.7% | – | 76.7% | 0.0% | – | – | 0 |
| C retrieval + Jev (`hybrid_k200.json`) | no | 63.3% | 76.7% | 86.7% | 0.0% | 50% | 0.61 | 735k |
| **C retrieval + Jev (`hybrid_k200_kw.json`)** | **yes** | **90.0%** | **96.7%** | **100%** | 0.0% | 90% | 0.89 | 834k |

*soft hit@1* counts a miss as a hit when the picked film also satisfies the query (shares ≥ 2 of the query's keywords with the target, or is the same franchise) — `analyze.py` computes it.

**Synthetic v2, distinctive (30), k=200, hybrid, keywords visible** (`eval/v2_k200.json`)

| system | hit@1 | hit@5 | violation | fast path | mean conf |
|---|---|---|---|---|---|
| A retrieval only | 63.3% | 83.3% | 3.3% | – | – |
| B retrieval + regex | 66.7% | 86.7% | 0.0% | – | – |
| **C retrieval + Jev** | **90.0%** | **96.7%** | 0.0% | 80% | 0.85 |

Miss buckets: twin 0, near 1, blind 2 — all three at conf < 0.65, so they go to System 2 rather than being recommended.

Earlier runs for the record: dense k=100 56.7% / dense k=200 66.7% / hybrid k=200 thr 0.80 60.0% hit@1 (`results_k100_v2.json`, `results_k200_v3.json`, `results_k200_hybrid.json`). Run-to-run variance on the synthetic set is ±5–7 points when candidates are close; the keyword fix moved it by +27, well outside that.

**Threshold sweep (`eval/hybrid_k200_kw.json`)** — fast-path share vs precision of fast-path picks:

| threshold | fast % | fast hit@1 | sys2 hit@1 |
|---|---|---|---|
| 0.50 | 93% | 93% | 50% |
| **0.65** | 90% | 93% | 67% |
| 0.75 | 83% | 92% | 80% |
| 0.85 | 80% | 96% | 67% |
| 0.90 | 73% | 95% | 75% |

Overall hit@1 is identical at every threshold. With keywords visible the confidence distribution is bimodal (hits cluster at 0.87–1.00, misses at ≤ 0.49 apart from the two franchise twins), so the gate matters less than before; 0.65 stays as a reasonable default. The two confident misses (≥ 0.70) are *Nanny McPhee* vs its sequel and *Bad Grandpa* vs *Dirty Grandpa* — same-premise pairs the query cannot separate.

### What moved the numbers

In order of impact on the synthetic set (hit@1):

1. **Keywords in Jev's option descriptions: 63.3% → 90.0%.** Retrieval already matched on keywords (BM25 + embedding text) but `Movie.short_summary()` — the text Jev sees per candidate — omitted them. "fire truck" and "zip line" each occur in exactly one catalog film; the retriever found it, the judge could not confirm it. Stage 1 and Stage 3 must see the same evidence. Cost: +13% Jev tokens. No change on the natural set (95.8% before and after), which is the expected shape: paraphrase queries never depended on the tags.
2. **k 100 → 200** — dense recall@k 73% → 83%; every newly reachable target became a Jev hit. Cost: 2× Jev tokens, +60 ms.
3. **Hybrid BM25 + dense** — recall@200 83% → 100% synthetic, 95.8% → 100% natural. Before the keyword fix it lowered synthetic hit@1 (more keyword-twins in the candidate set and a judge that could not tell them apart); after the fix hybrid + visible keywords is the best configuration on every set.
4. **Director + release year in embedding text** — rescued cast/crew-driven queries (Minority Report, The Hangover Part II).
5. **Cast + director in Jev option descriptions** — same class of bug as #1, smaller instance.
6. **Threshold 0.80 → 0.65** — fast-path share 27% → 43% at the time; now largely moot because confidences are bimodal.

### Remaining misses

`analyze.py` buckets every Jev miss: **twin** (pick shares ≥ 2 of the query's keywords with the target, or same franchise base title — the pick also satisfies the query), **near** (target at rank 2–3), **blind** (no usable signal).

| run | misses | twin | near | blind |
|---|---|---|---|---|
| synthetic, keywords hidden (`hybrid_k200.json`) | 11/30 | 4 | 4 | 3 |
| synthetic, keywords visible (`hybrid_k200_kw.json`) | 3/30 | 2 | 1 | 0 |
| synthetic v2 distinctive (`v2_k200.json`) | 3/30 | 0 | 1 | 2 |
| natural (`natural_kw.json`) | 1/24 | 0 | 0 | 1 (Moon, runtime bucket) |

What is left:

- **Same-premise pairs** — *Nanny McPhee* vs *…and the Big Bang* (conf 0.93), *Bad Grandpa* vs *Dirty Grandpa* (0.81). Jev picks the more canonical film; the query has no signal to separate them. Label noise, not a ranking error. The v2 set removes these by construction.
- **Near-misses at conf < 0.65** — *Room* → *John Q* (0.42), *Asterix at the Olympic Games* → *Gladiator* (0.45), *Blue Streak* → *Hot Fuzz* (0.49), *Babylon A.D.* → *Contraband* (0.26). All route to System 2, where the LLM sees the shortlist.
- **Runtime bucket quantisation** — no `under_100_min` bucket; "short" maps to ≤ 90. Adding a bucket, or only enforcing the cap when the text contains a number, would fix Moon.
- **`good_match_exists` pessimism** — occasionally says "no" while the argmax is correct. Eval scores the argmax; the UI would show "no match". Not observed since the keyword fix.

### Reproducing

```bash
# baselines only, fully offline
python evaluate.py --n 30 --no-jev
python evaluate.py --queries eval/queries_natural.jsonl --n 50 --mode dense --no-jev

# with Jev (costs tokens: ~28k per query at k=200)
python evaluate.py --n 30 --k 200 --out eval/hybrid_k200_kw.json
python evaluate.py --distinctive --n 30 --k 200 --out eval/v2_k200.json
python evaluate.py --queries eval/queries_natural.jsonl --n 50 --k 200 --out eval/natural_kw.json

# analysis, offline
python analyze.py eval/hybrid_k200.json
```

`--mode dense|bm25|hybrid` overrides `RETRIEVAL_MODE`; `--k` overrides `RETRIEVAL_K`; `--regen` rebuilds the synthetic set from `--seed`; `--distinctive` builds/uses the v2 set. **Always pass `--out`** — the default `eval/results.json` is overwritten by every run, including `--no-jev` runs, and `analyze.py` needs a file that contains system C.

Saved results in `eval/` (current config = hybrid, k=200, thr 0.65, keywords visible to Jev): `hybrid_k200_kw.json` (synthetic), `v2_k200.json` (synthetic v2), `natural_kw.json` (natural — headline). Pre-keyword-fix: `hybrid_k200.json`, `natural_hybrid_jev.json`. Older: `results_k200_v3.json` (dense, thr 0.70), `results_k200_hybrid.json`, `results_k100*.json`, `results_k30.json`, `ablation_*.json` / `natural_ablation_*.json` (retrieval-only per mode).

## Tests

```bash
pytest
```

54 tests, fully offline: `httpx.MockTransport` fakes Jev with a schema-valid responder, `HashingEmbedder` replaces SentenceTransformers, `TemplateGenerator` replaces the LLM. Coverage: CSV merge and JSON column parsing, embedding text format, index build/persist/reload and fingerprint-based rebuild, BM25 and RRF, all three retrieval modes, seed-based retrieval excluding seeds, Jev payload shape and the 255-option cap, answer parsing and type inference, retry policy (429/529 retried, 422 not), every gate branch (fast, System 2 clarify, System 2 recommend, no match, threshold boundary, vague request), user-constraint override and filtering, taste mode with and without a note, eval query-set generation (incl. distinctive v2), miss classification, and metrics.

The Streamlit page is exercised with `streamlit.testing.v1.AppTest` (example click, mode switch, picker + note + button, criteria toggles), not under `pytest` because it needs a live Jev key.

## Known limitations

- **Latency** — each Jev call is ~300–400 ms from this location, not the sub-100 ms the spec targeted; the constraint call is hidden behind retrieval but the decision call is on the critical path. End-to-end ~0.7–0.8 s.
- **Token cost** — ~28k Jev input tokens per request at k=200 (option descriptions dominate; keywords added ~13%). k=100 halves it at a recall cost.
- **Synthetic eval leak** — see Query sets. Retriever comparisons must use the natural set.
- **Catalog** — TMDB 5000 is 2017-era; no films after that.
- **Graphic-content heuristic** — `Horror` genre or a small keyword list; no content-rating field in the dataset.
- **Franchise disambiguation** — unresolved without a year or ordinal in the query.

## Tech stack

Python 3.12 · pandas · pydantic v2 · httpx · sentence-transformers 3.4.1 / transformers 4.46.3 (pinned for torch 2.4) · faiss-cpu · anthropic SDK · streamlit · pytest. TypeSafe Jev via raw HTTP (`/v1/systemone`).

## License

MIT — see `LICENSE`. TMDB data is subject to [TMDB's terms of use](https://www.themoviedb.org/terms-of-use) and is not redistributed here.
