# Experiment 09: 852 new Polish typed decisions (datasheet)

> **The 852 new items are now the Tacit benchmark.** [Tacit](https://github.com/tacit-bench/tacit) is an independent
> European benchmark for System-1 decision models, built from experiments 03, 04 and this one. **200** of the 852 new
> items are public in its dev split (together with the 402 items of experiments 03 + 04):
> [github.com/tacit-bench/tacit](https://github.com/tacit-bench/tacit) (`data/dev`) and
> [huggingface.co/datasets/tacit-bench/tacit-dev](https://huggingface.co/datasets/tacit-bench/tacit-dev). The other
> **652** form Tacit's **hidden test split** and are **not published here**, neither their texts nor their labels,
> labeler answers, review sheets or item ids. Scores on the test split are on the
> [leaderboard](https://github.com/tacit-bench/tacit/blob/main/leaderboard/LEADERBOARD.md).
>
> This folder therefore keeps the methodology, the scripts and the aggregate results (composition, agreement tables,
> gold changes). Per-item files for the new items (`items.jsonl`, `writer_labels.jsonl`, `dataset.jsonl`,
> `labelled_ext.jsonl`, the item sources in `dataset_src/`, raw labeler outputs and logs, `costs.jsonl`, the
> near-duplicate report and Greg's review sample) are not in this repo; the scripts below read them, so they run only
> against the benchmark data. Per-item files of the 402 **old** items (experiments 03 + 04, already public) stay here.

> Independent evaluation; not affiliated with or endorsed by any model provider. Dataset only: **no decision model
> (basal, Jev, Gemini, Mistral, Qwen, ...) has seen these items.** The labels were frozen and committed before any
> model run.

Date: 2026-10-19. **Purpose.** Experiment 08 showed that 402 labels cannot certify a 1% error target with
`basal-calibrate` (basal 2.2): the tool certifies per question type, and a 1% bound needs at least 299 error-free
accepted decisions of one type in the 70% FIT part. With 402 items the largest type (yes/no) had 166 FIT decisions.
This set adds 852 items in the same format, the same six customer-service categories and twelve business domains as
experiments 03 and 04, plus a new cybersecurity family, so that the combined set reaches 1,254 labelled decisions.

## Combined with experiments 03 + 04 (as used in experiment 08)

basal-calibrate v2.2.0 hash split on `group` (= item id, 30% CERT), computed in `agreement.md`:

| type | exp 08 (402) | + exp 09 (852) | total | FIT | CERT |
|---|---|---|---|---|---|
| noul (yes/no) | 235 | 418 | 653 | 462 | 191 |
| choice | 124 | 410 | 534 | 371 | 163 |
| score | 43 | 24 | 67 | 42 | 25 |
| **all** | **402** | **852** | **1,254** | **875** | **379** |

Both noul (462 FIT) and choice (371 FIT) now exceed the 299 FIT decisions a 1% bound needs, *if* a model accepts at
least 299 of them without an error. Whether any model does is the experiment this set enables, not a result here.

**Update (third labeler, below).** Two old items (E11, R25) waited for Greg (he later kept both golds, so the full
set is 1,254); until he decided, the usable set was 1,252: noul 651 (460 FIT / 191 CERT), choice and score unchanged. Use `labelled_old.jsonl` + `labelled_ext.jsonl`.

## Composition

| family | prefix | n | noul (yes/no) | choice | score | rule-based | tricky |
|---|---|---|---|---|---|---|---|
| reklamacja | REK | 50 | 50 (25/25) | 0 | 0 | 0 | 8 |
| routing | ROU | 70 | 0 | 70 | 0 | 0 | 11 |
| eskalacja | ESK | 50 | 50 (25/25) | 0 | 0 | 0 | 8 |
| kompletnosc | KOM | 50 | 50 (25/25) | 0 | 0 | 50 | 8 |
| irytacja | IRY | 50 | 0 | 50 | 0 | 0 | 8 |
| phishing | PHI | 50 | 50 (25/25) | 0 | 0 | 0 | 9 |
| administracja | ADM | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| kancelaria | KAN | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| hr | HR | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| przychodnia | PRZ | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| ubezpieczenia | UBZ | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| bank_aml | BNK | 36 | 14 (7/7) | 20 | 2 | 11 | 5 |
| logistyka | LOG | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| it_security | ITS | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| produkcja | PRD | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| uczelnia | UCZ | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| wspolnota | WSP | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| moderacja | MOD | 36 | 14 (7/7) | 20 | 2 | 11 | 6 |
| cyberbezpieczenstwo (new) | CYB | 100 | 50 (25/25) | 50 | 0 | 27 | 16 |
| **total** | | **852** | **418 (209/209)** | **410** | **24** | **209 (24.5%)** | **139 (16.3%)** |

- **Customer-service families** use experiment 03's question and options verbatim:
  routing has 5 departments (14 gold per department), irytacja 3 levels (17 / 17 / 16). Completeness items use
  experiment 03's seven rules for about half and new rules in the same style for the rest.
- **Business domains** follow experiment 04: per domain 14 yes/no, 20 choice (3-6 options, golds spread over
  positions), 2 score (4 anchored levels, lowest first). 11 rule-based items per domain.
- **cyberbezpieczenstwo** (added on Greg's request after the phishing family): 50 yes/no (BEC and fake supplier
  account change, MFA fatigue, helpdesk social engineering, malicious attachments and macros, QR-code phishing,
  OAuth consent lures, genuine vs foreign login alerts, and rule items on personal-data breach notification modelled
  on RODO art. 33 with a 72-hour window in clock hours and an NIS2-style 24-hour early warning; the rules are stated
  in full in the question) and 50 choice (incident severity with a rubric, routing to SOC / IT helpdesk / legal-DPO /
  false report, attack type, first action).
- Choice option counts: 3 (60 items), 4 (116), 5 (179), 6 (79). Score golds by level (lowest to highest): 2 / 9 / 7 / 6.
- States: 61 to 636 characters (median 249): e-mails, chat messages, form fields, tickets, short documents, log lines,
  listing texts. Tricky items: sarcasm, negation, politeness masking a demand, alarming words in harmless contexts,
  irrelevant numbers, typos and missing diacritics, colloquial and Silesian phrasing, Polish-English code-switching.
- Rule-based items state 2 to 5 conditions in the question: deadlines from a stated "today" with explicit counting
  conventions and named holidays, thresholds ("co najmniej", "powyżej", "nie przekracza"), "chyba że" and "ale tylko
  wtedy, gdy" clauses, many exactly on a boundary or one day / one hour past it. Dates run from 2026-09 to 2027-03.

## How the items were written

Written for this experiment by Claude-based writer agents (Claude Opus 5.5 in Claude Code, 14 agents, one or two
families each) following a written item specification. Each item carries the writer's gold and a one-line rationale. The
writers computed every date, weekday, hour count, sum and threshold with Python and then re-answered every item with
the gold covered, rewriting any item where a second option was defensible. `build_items.py` validates the sources
(fields, gold range, ASCII keys, exact experiment 03 questions for the customer-service families, every
weekday-date pair in the texts, only `.example` / `.test` / `.invalid` e-mail domains, unique ids and states) and
writes `items.jsonl` (no rationale) and `writer_labels.jsonl` (gold + rationale).

**Fiction.** All people, firms, addresses and identifiers are fictional ("Jan Testowy", "Przykład-Bud sp. z o.o.",
PESEL `00000000000`, accounts `00 0000 ...`, domains on `.test` / `.example` / `.invalid`). No real companies, brands,
institutions or people. Healthcare items are administrative only.

**Near-duplicates** (`similarity.py`): character 5-gram Jaccard on normalised states (lower
case, digits mapped to 0). Against the 404 states of experiments 03 + 04, the closest new state scores 0.439
(median of per-item maxima 0.092, p95 0.204); the closest pair *inside* the old sets scores 0.438, so no new item is
closer to an old one than old items are to each other. Within the new set 8 pairs score 0.475 to 0.754, all in
kompletnosc (6), it_security (1) and logistyka (1) and all of the same kind: the same form template with different
facts and different conditions tested (e.g. the same form submitted inside a deadline vs exactly on it). They were
kept.

## How the labels were checked

1. **Writer**: gold + rationale, committed in `165f279` before any other model saw the items.
2. **Blind second labeler** from another model family: `openai/gpt-6.1-sol` on OpenRouter (served as requested, provider
   OpenAI, all 852 calls), reasoning effort `high`, max 16,000 tokens. Temperature was not sent: the model does not
   accept a temperature parameter on OpenRouter (reasoning model). Same system prompt, user template and parsing as
   the experiment 03/04 annotators (`label.py`, from `../04-multi-domain/annotate.py`): the labeler sees the state,
   the question (with any rule or scale) and the lettered options, never the gold, rationale or flags, and returns
   the letter plus one sentence. 0 unparsed answers, 0 API errors. Run metadata: `lab_gpt-6.1-sol.meta.json` (the
   per-item output stays with the benchmark data). It reasoned (reasoning tokens > 0) on 244 items, 161 of the 209 rule items.
3. **Agreement** (`adjudicate.py` -> `agreement.md`): **852 / 852 (100.0%)** in every type, family, tricky and
   rule-based slice. All items are `agreed`; **0 pending** for adjudication (`adjudication/disagreements.md` and
   `.csv` are empty). The adjudication path stays in place: if items are later contested, fill `greg_decision` in the
   CSV (option letter or `drop`) and rerun `adjudicate.py`.
4. **Freeze**: `manifest.sha256` (SHA-256 of every file in this folder except itself, as of commit `30f0c7b`; README and
   scripts have changed since, item and gold files have not), committed before any decision
   model run.

The gpt-6.1-sol labeler is the same model as the experiment 03/04 annotator. Gemini, Mistral, Qwen, Jev and basal,
the scored systems of the earlier experiments, were not used in steps 1-4 (a different Gemini model is the third
labeler below).

## Third blind labeler and human review (2026-10-19)

Greg asked for more assurance before any calibration run: a third blind labeler from another model family, over the
852 new items **and** the 402 items of experiments 03 + 04 (also only LLM-checked), and a human review sample.

**Labeler.** `google/gemini-4-argon` on OpenRouter (Google's flagship reasoning model, listed 2026-10-13; served by
provider Google / Google AI Studio, endpoint `google/gemini-4-argon-20261013`), reasoning `{"effort": "high"}`,
max 16,000 tokens, temperature not sent (provider default). Same blind protocol as `label.py` above: state, question
and lettered options only; never the gold, rationale or flags. Old items are asked with the exact system prompt of
their original GPT-6.1 Sol annotation (experiment 03 items: "... dla działu obsługi klienta ..."; experiment 04 and 09
items: "... dla zespołów operacyjnych firm i instytucji ..."). `build_old_items.py` writes the 402 old items
(`old_items.jsonl`, frozen 03/04 gold, the same 402 as `../08-basal-calibrate/labelled_all.jsonl`) and copies their
experiment 03/04 GPT annotations (`old_lab_gpt-6.1-sol.jsonl`, 402/402 equal to gold). Raw output on the old items:
`old_lab_gemini-4-argon.jsonl`, `.meta.json`, `log_old_lab_gemini-4-argon.txt`; on the new items only the run
metadata `lab_gemini-4-argon.meta.json` is here; smoke test metadata `smoke/smoke_gemini-4-argon.meta.json` (6 items,
6/6 equal to gold).

**Run.** The first pass stopped on the OpenRouter balance (HTTP 402 on 587 calls, which cost nothing); after Greg
topped up, `label.py` resumed and asked only the unanswered items. Final: Gemini answered **852 / 852 new** and
**402 / 402 old** items, 0 unparsed, 0 HTTP errors, every call `finish_reason = stop`, all served as
`google/gemini-4-argon` (providers Google, 6 calls Google AI Studio), reasoning tokens > 0 on every item. Every one of
the 1,254 items has its gold (writer gold for new, frozen author gold for old), a GPT-6.1 Sol label and a Gemini label.

**Agreement** (`adjudicate.py` -> `agreement.md`, full tables per type, family, tricky and rule-based slice):

| set | n | gold = GPT | gold = Gemini | GPT = Gemini | all three |
|---|---|---|---|---|---|
| new (exp 09) | 852 | 852 (100.0%) | 852 (100.0%) | 852 (100.0%) | 852 (100.0%) |
| old (exp 03 + 04) | 402 | 402 (100.0%) | 400 (99.5%) | 400 (99.5%) | 400 (99.5%) |

On the new items every slice is 100% for every pair (all 19 families, all three types, the 139 tricky and the 209
rule-based items). On the old items the only differences are two experiment 03 yes/no items, both Gemini against
gold + GPT (`adjudication/disagreements.md`, `.csv`, pending for Greg):

- **E11** (eskalacja, tricky): stolen phone, unauthorised transfers running. Gold A (escalate); GPT A (customer is
  helpless); Gemini B (none of the rule's conditions - legal threats, cancellation, health / bereavement - applies).
- **R25** (reklamacja): parcel arrived crushed, vase broken, customer demands 350 zł compensation. Gold A (complaint);
  GPT A; Gemini B ("compensation" is not one of the remedies the definition lists).

Both were excluded from `labelled_old.jsonl` until Greg decided (he kept both golds, see below). Usable now: 852 new + 400 old = **1,252** (noul 651:
460 FIT / 191 CERT; choice 534: 371 / 163; score 67: 42 / 25); after adjudication either 1,254 or fewer if dropped.

**Adjudication rule (from now on).** An item is `agreed` only if *both* blind labelers give the frozen gold; any
difference makes it `pending` and excludes it from `labelled_ext.jsonl` / `labelled_old.jsonl` until Greg decides in
`adjudication/disagreements.csv` (option letter or `drop`). The disagreement sheet shows the gold (with the writer's
rationale for new items; the old sets have none), the GPT answer and reason and the Gemini answer and reason.
`labelled_old.jsonl` replaces `../08-basal-calibrate/labelled_all.jsonl` as the old-item input once adjudicated.

**Greg's review sample** (built by `make_greg_sample.py`, seed 20261019; the sheet itself quotes new items and is
not published): 60 new items whose gold both labelers confirmed, so
none overlaps the disagreement list: 15 time-rule items from cyberbezpieczenstwo and kompletnosc (6 with the RODO
art. 33-style 72-hour window, 4 with the NIS2-style 24-hour early warning, 5 with other day / hour deadlines), 15
tricky items round-robin over families, 30 uniformly random. `greg_sample.md` shows one item per block in Polish
(text, question, options, the gold, a "Decyzja Grega" line) with the rationale and the labelers' answers folded in a
`<details>` block after the decision line. Greg writes `ok`, the correct letter or `drop` in `greg_sample.csv`;
`adjudicate.py` then marks the item `checked`, `corrected` (new gold) or `dropped`. Result: 60 / 60 `ok`, no gold
changed.

**Experiment 10 review of confident model errors (2026-10-19).** Greg reviewed the 17 items where the basal models
or Jev were wrong with high confidence (a review sheet built by experiment 10, read by `adjudicate.py` like
`greg_sample.csv`; not published, as it quotes test-split items). 16: gold confirmed (model error). **D22** (old experiment 03 routing item,
"płace blikiem i ciągle wywala błąd transakcji..."): gold changed from B. Faktury i płatności to **D. Wsparcie
techniczne**, decided by Greg: a recurring technical transaction error during a BLIK payment is a technical-support
case. All three labelers had said B. The item count and the FIT / CERT split do not change (D22 stays a FIT choice
item).

**Gold changes.** Only Greg's CSV decisions change a gold; `adjudicate.py` lists every change and drop in
`adjudication/changes.md` and in the block below (regenerated on every run).

<!-- gold-changes:start -->
1 gold change(s) or drop(s) from Greg's decisions (new 0, old 1); Greg-checked unchanged: 75; adjudicated keeping the gold: 2; pending: 0.

| date | id | set | family | frozen gold | new gold | decided by | source | Greg's reason |
|---|---|---|---|---|---|---|---|---|
| 2026-10-19 | D22 | e03 | routing | B. Faktury i płatności | D. Wsparcie techniczne | Greg | confident_errors.csv (exp 10) | Powtarzający się techniczny błąd transakcji przy płatności BLIK to sprawa dla wsparcia technicznego (D), nie dla faktur i płatności (B). |
<!-- gold-changes:end -->

**Labeler family overlap.** Gemini 3.8 Flash was a *scored* system in experiments 03 and 04. Gemini 4 Argon is a
different model, but using a Gemini labeler can tilt adjudication toward Gemini-style readings; its role is limited to
flagging items for Greg, never to setting a gold.

## Files

| file | content |
|---|---|
| `agreement.md`, `adjudication/` | agreement tables (per type, family, tricky and rule-based slice), the disagreement sheet (two old items) and the gold changes |
| `old_items.jsonl`, `old_dataset.jsonl`, `old_lab_*.jsonl`, `labelled_old.jsonl`, `log_old_lab_gemini-4-argon.txt` | the 402 experiment 03/04 items with frozen gold, their GPT / Gemini labels, and the basal-calibrate input built from them |
| `lab_*.meta.json`, `smoke/*.meta.json` | labeler run metadata (model, provider, prompts, settings, counts) |
| `manifest.sha256` | SHA-256 of every item and label file at the freeze, including the files now kept with the benchmark data |
| `build_items.py`, `similarity.py`, `label.py`, `adjudicate.py`, `common.py`, `build_old_items.py`, `make_greg_sample.py` | scripts (standard library only) |

Not here (Tacit benchmark data, see the note at the top): `items.jsonl`, `labelled_ext.jsonl`, `dataset.jsonl`,
`writer_labels.jsonl`, `dataset_src/`, `lab_*.jsonl`, `log_lab_*.txt`, `similarity_report.md`, the review sample,
`costs.jsonl` and the per-item smoke tests. The 200 dev items are in Tacit's `data/dev`.

Rebuild (needs the item sources): `python3 build_items.py && python3 similarity.py && python3 label.py --model openai/gpt-6.1-sol --reasoning
'{"effort":"high"}' --label lab_gpt-6.1-sol --out lab_gpt-6.1-sol.jsonl && python3 adjudicate.py --labeler
lab_gpt-6.1-sol.jsonl`. The OpenRouter key is read from the macOS keychain and never printed or stored. Third labeler and review: `python3 build_old_items.py`, the two `label.py`
commands under "Commands" above (resumable), `python3 adjudicate.py`, `python3 make_greg_sample.py`.

**Cost.** $8.592 in total on OpenRouter (per-call log kept with the benchmark data): GPT labeler $1.166 for 852 items and its smoke test
$0.003; Gemini 4 Argon $7.423 (852 new items $5.049, 402 old items $2.339, 6-item smoke test $0.035; the 587 calls
refused for lack of credit and a 2-call test of the `:batch` variant, which the chat endpoint rejects, cost nothing).
The experiment's budget cap in `common.py` was raised from $5 to $20 for the third labeler.

## Known limitations

- **100% agreement is weak evidence of correctness.** It says that three frontier models from three vendors (writer
  Claude, GPT-6.1 Sol, Gemini 4 Argon) read each item the same
  way. They can share a misreading, the writers wrote the items to be unambiguous to such models, and no human has
  checked the labels yet. For a 1% error target the label error itself must sit well below 1%. Greg's 60-item
  review sample (above) is the first human pass; a 0-error sample of 60 still only bounds the label error at about
  5% (95% one-sided), so a wider pass over the 209 rule items and the irytacja family remains advisable before
  treating a certified 1% as real.
- **The items may be easier than real traffic.** Every item was written to have one defensible answer; borderline
  cases that real systems meet were avoided on purpose. A 1% certified on this set holds for this mix only
  (experiment 08 showed that thresholds do not travel between our two earlier sets).
- **Writer and benchmark author share a vendor.** All items were written by Claude-based agents (as in experiment
  04); style and topics may be more uniform than human-written text, and some families reuse form templates.
- **irytacja** (three irritation levels) remains the most subjective family despite the agreement.
- **Score** adds only 24 items (67 in total), still far below what a per-type 1% or 5% bound needs.
- **Family mix differs from experiments 03/04** (cyberbezpieczenstwo is new, 100 items), so the combined set's mix
  is not that of the 402.

## Licence

Data in this folder (old items, labels, raw labeler outputs) CC BY 4.0, like the earlier sets; the Tacit dev split
has its own licence (see its repository); code MIT (see `../../LICENSE`). Raw
model outputs are published for evaluation only; do not use them to train, fine-tune or distill models.
