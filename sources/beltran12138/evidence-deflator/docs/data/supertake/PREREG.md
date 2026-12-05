# Pre-registration · Supertake's "Top takes": the best of how many, and better than random baskets? (2026-12-01)

Supertake (seed round of $20M announced 2026-11-23) turns a sentence about the world into a basket of US stocks, a "take". Takes run with real money through a connected brokerage, or in Practice Mode with simulated money. Published takes have public pages showing a return "since" the take's record began. The home page shows five "Top takes" with their returns. This file fixes, before the full set of take pages or any price data is fetched, what will be computed and what each result will be taken to mean. Results go under "Results" without changing anything above that heading.

Two questions:

1. **Of how many is the home page's top five the best, and what does the rest of that set look like?**
2. **Does any of the top five beat what random baskets of the same shape, built from the same names over the same days, give for a set of that size?**

## What was looked at before writing this

All fetched 2026-12-01, about 13:30–13:45 UTC, with a browser user agent, while reading a news article about Supertake. Raw responses are in `~/dc-data/supertake/2026-12-01/` with an MD5 manifest (53 files).

- The home page, `/vision`, `/terms`, `/robots.txt` (`Allow: /`) and `/sitemap.xml` (1,955 URLs, 1,949 of them take pages `/t/<id>`).
- The five take pages linked from the home page's "Top takes". All five are labelled **Practice**. Returns shown: +28.3% (since Sep 29), +21.9% (Sep 29), +18.4% (Oct 1), +17.0% (Sep 30), +16.6% (Sep 29).
- A random sample of 40 take pages from the sitemap (Python `random.seed(1)`, `random.sample`). Seen: 35 Practice, 5 Real money; 36 show a return; median −3.85%, 13 of 36 above zero, maximum +11.5%. Of the 15 that began between Sep 28 and Oct 5, median −6.3%, 3 above zero.

So the direction of Question 1 is already visible in a sample. What is fixed here is the full count and the test in Question 2, which needs prices and has not been run. No price data has been fetched.

**Terms of Service.** Supertake's terms say users agree not to "engage in or use any data mining, robots, scraping, or similar data gathering or extraction methods", while `robots.txt` allows all paths. The owner of this audit decided to proceed with a rate-limited read of public pages. Raw pages are not republished; the repository gets one summary row per take, without user handles.

## What the pages say (no data needed)

- **Practice results are simulated.** The home page footer: *"Returns are since each take's record began. Practice takes show simulated results; no money was invested in them."* The terms add that Practice results do not reflect execution, fees or behaviour with real money at risk.
- **A take page shows**: Practice or Real money; the return and its start ("since Sep 29"; some Real money takes add "after money added"); the number of copies; "Copied from" when it is a copy; its baskets, each with a weight and its tickers; and cash with a weight. It does not show per-ticker weights, a return history, or how the return is computed for a running take. The holdings shown are those at fetch time.
- **The best-of-N bar.** Evidence Deflator's bar for the best of N records is one-sided 2.275% / N (Bonferroni; `src/forecast_score.py` `bar(N)`). For N ≈ 1,900 that is about 1.2 × 10⁻⁵.

## Data

- **T0** is the start of the run on the run day.
- **Pages.** `GET /sitemap.xml` and the home page at T0; then every `/t/<id>` in that sitemap, at most one request per 2 seconds, user agent `evidence-deflator-audit/1.0 (+https://evidencedeflator.com/audits/)`; then the home page again at the end. Raw responses go to `~/dc-data/supertake/<T0 date>/` with an MD5 manifest, not to the repository. Script: `tools/supertake_fetch.py`.
- **Parsed per take**: mode (Practice / Real money), shown return, since date, the "after money added" flag, copies, whether it is a copy, baskets (weight, tickers), cash weight. A page that returns an error or cannot be parsed is counted and listed, not dropped silently. Script: `tools/supertake_board.py`.
- **Population P**: takes with HTTP 200, a shown return and a since date. **N = |P|**.
- **Top five**: the home page's "Top takes" at T0. If the list at the end of the crawl differs, both lists are reported and the T0 list is used.
- **Prices**: Yahoo Finance daily chart (`query1.finance.yahoo.com/v8/finance/chart`), adjusted close, for every ticker held by any take in P, and SPY. Year of a since date: 2026. **Entry** = close of the first trading day on or after the since date. **Exit** = last close before T0.

## Replication gate (applies to Question 2)

For each top-five take, its return is recomputed from its page: each basket at its stated weight, split equally among its tickers, cash at its stated weight earning nothing, bought at entry and held to exit.

- |recomputed − shown| ≤ 5 percentage points → **comparable**.
- Otherwise → **not comparable**. Question 2 is still computed with the shown return for that take, and the result is marked "the shown return could not be reproduced from the page's holdings". Possible reasons are listed, not tested: changed holdings, rebalancing, dip-buying, unequal weights within a basket.

## Q1 · primary (descriptive, fixed reads): of how many is the board the best?

Reported:

- N; how many are Practice and how many Real money; median shown return; share above zero; share above SPY over the same days.
- Each top-five take's rank in P by shown return, and whether the board's five are the five highest shown returns in P.
- For each top-five take, its **cohort**: takes in P whose since date is within 3 calendar days of its own. Reported: cohort size, median, share above zero, and the cohort's rank of the top take.

Reads:

- The board's five are the five highest shown returns in P → "the board is a sort by shown return over N takes".
- Otherwise → "the board is not a plain sort; it differs from the top five by shown return as listed".
- The share of Practice among the board's five is compared with the share in P, descriptively.

## Q2 · primary: better than random baskets of the same shape?

For each top-five take:

- **Pool U**: every distinct ticker held by any take in P that has an entry and an exit price for that take's dates. Tickers without prices are listed and left out of U.
- **Random basket**: the same number of baskets, the same number of tickers in each, the same basket and cash weights. Tickers are drawn uniformly from U without replacement within the take, split equally within a basket, bought at the take's entry and held to exit.
- **M = 200,000** random baskets. p = (number of random baskets with return ≥ the take's shown return + 1) / (M + 1).

Reads:

- p ≤ 0.02275 / N → "beats random baskets from the same names by more than the best of N takes would by chance".
- p > 0.02275 / N → "for a board drawn from N takes, this return is within what random baskets of the same shape give by chance".
- p against the single-record bar of 0.02275 is reported too, labelled as the bar for a take looked at on its own, which is not how the board selects.

Prediction, written before any price is fetched: none of the five clears 0.02275 / N.

## Secondary (reported, not concluded on)

- Practice and Real money separately: N, median, share above zero.
- How many Real money takes show "after money added". The page does not say whether those returns are time-weighted.
- Copies against shown return: Spearman's rho over takes with at least one copy, and the share of all copies going to the top 10% of takes by shown return.
- Copies against their originals, where both are in P: the median difference in shown return.

## What this does not test

- **Skill over a longer period.** Most takes are a few weeks to two months old.
- **Real fills.** Practice results are simulated; Real money results come from the page, not from brokerage records.
- **Whether a take's AI-built basket fits its sentence.**
- **Timing.** Random baskets keep the take's dates, so the test gives no credit or debit for when a take began.
- **Holdings over time.** Only the holdings at T0 are visible.

## Results

Written 2026-12-01 after the run. Numbers: [`2026-12-01/results.json`](2026-12-01/results.json) (pre-registered) and [`2026-12-01/posthoc.json`](2026-12-01/posthoc.json) (post hoc).

### Run

- T0 = 2026-12-01T13:57:36Z (08:57 ET, before the open). Exit = close of 2026-11-30.
- The sitemap at T0 listed 1,950 take pages. 1,934 returned HTTP 200; 16 timed out (status 0) and are listed in `results.json` under `errors`, not refetched. 81 pages show no return (not yet running). **N = 1,853.**
- The crawl took four hours, not the hour planned: the site answered slowly (about 7 s a page). It ended at 17:59Z. Almost every page was read while the market was open, so a page's shown return includes part of 1 December, while exit is the 30 November close. See deviations.
- The home page's five "Top takes" were the same five takes, in the same order, at the start and at the end of the crawl.
- 19 of 2,432 held symbols have no Yahoo price: 12 crypto tickers (ADA, SOL, DOGE and others, which Yahoo lists under another symbol), 4 option contracts, GLDD, OURA and WWD. They are left out of pool U. No top-five take holds any of them. U has 2,405 tickers.

### Q1

- N = 1,853: 1,555 Practice, 298 Real money. Median shown return −2.8%; 38.3% above zero; 50.6% above SPY over the same days.
- The board's five rank **1, 2, 12, 3, 4** in P by shown return. So the pre-registered read is "**the board is not a plain sort**": the board's third take (+18.4% on the board at T0) showed +15.3% when its page was read at 16:52Z, and ranks 12th; the fifth highest in P is a different take (+16.4%). This read is confounded by timing (pages were read hours apart, during trading), so it cannot separate "not a sort" from "a sort at a different moment".
- The board's five are all Practice; in P, 84% are.
- Cohorts (since date within 3 days): 488 to 568 takes each, medians −5.55% to −5.9%, 33% to 35% above zero; SPY over the same days −3.9% to −4.3%. Within its cohort, each board take ranks 1, 2, 7, 3 and 4.

### Replication gate

All five pass. Recomputed at the 30 November close against the shown return: 26.2 vs 26.3, 22.6 vs 21.9, 15.4 vs 15.3, 16.0 vs 17.8, 20.0 vs 16.9.

### Q2

| Board # | Shown | Random baskets ≥ shown (of 200,000) | p | Clears 0.02275 / 1,853 = 1.23 × 10⁻⁵ | Clears 0.02275 (single record) |
|---|---|---|---|---|---|
| 1 | 26.3% | 0 | 5.0 × 10⁻⁶ | **yes** | yes |
| 2 | 21.9% | 2 | 1.5 × 10⁻⁵ | no | yes |
| 3 | 15.3% | 4,564 | 0.023 | no | no (just above) |
| 4 | 17.8% | 64 | 3.2 × 10⁻⁴ | no | yes |
| 5 | 16.9% | 45 | 2.3 × 10⁻⁴ | no | yes |

Pre-registered read for #1: "beats random baskets from the same names by more than the best of N takes would by chance". For #2 to #5: "within what random baskets of the same shape give by chance". **The prediction (none of the five clears) was wrong for #1.** Its p is at the floor that M = 200,000 can resolve.

### Secondary

- Real money takes showing "after money added": 31 of 298.
- Copies: 184 takes have at least one; 680 copies in all. Spearman's rho between copies and shown return: 0.17. The top 10% of takes by shown return hold 47% of all copies.
- 249 takes in P are copies; 248 have their original in P. Median copy minus original: −4.65 percentage points; the median copy started 32.5 days after its original.

### Post hoc (not pre-registered): is the random-basket null calibrated?

Script: `tools/supertake_posthoc.py`. The same null was run for every take in P whose tickers all have prices (1,683 takes, 2,000 random baskets each). If takes behaved like random baskets of their shape, about 2.5% would land in each 2.5% tail.

- **15.3%** land in the upper tail and **19.1%** in the lower tail. Measured as z against its own null, takes have a standard deviation of **2.27**, not 1.
- So takes are far more spread out than random baskets of the same shape, in both directions, and more of them are below the null's lower tail than above its upper tail. A take built on one theme holds correlated names, and random draws do not. The null is too narrow, and the pre-registered Q2 overstates every take's rarity.
- Board #1's z is 5.9; among the 1,683 takes, 26 have a higher z. Divided by the spread of z across takes (2.27) it is 2.6, one-sided p ≈ 0.005, far above 1.23 × 10⁻⁵.
- Board #1 and #2 share 10 of their tickers (IT services and government consulting: ACN, IBM, EPAM, BAH, CACI, LDOS, SAIC and others). The top two of the board are one sector bet, not two results.
- Board #3 holds 25% in SOXS, a 3× inverse semiconductor ETF, which the null treats as one ordinary ticker.

**Reading the two together.** The pre-registered test clears #1. The post-hoc check shows that test cannot be trusted at this tail: the null is too narrow for theme baskets, and against the spread of real takes #1 is unremarkable for a set of 1,853. This audit takes the post-hoc reading as the finding and reports the pre-registered result and the failed prediction beside it.

### Deviations

1. **Pre-registration frozen locally, not published before the run.** Commit `1956a0a` and the MD5 of this file (`202e7192e56682814dbf4093ca2c299e`) were recorded before the full fetch. It was not pushed until after.
2. **Matching board entries to pages.** The pre-registration did not say how; the first script matched by title. Titles are not unique (copies keep the title), and 3 of 5 had several matches. Changed, before any Q2 number for those three was seen, to the take id that the board's own list carries. The other two Q2 numbers had already been seen.
3. **Timing.** Pages were read 14:00–17:59Z, mostly during trading on 1 December. Exit is the 30 November close. The gate absorbed this for all five.
4. **Copy-vs-original** was missing from the first script and added after the main results were seen. It does not touch Q1 or Q2.
5. **Earlier exploratory read.** 47 pages were read before this file was written (listed above).
