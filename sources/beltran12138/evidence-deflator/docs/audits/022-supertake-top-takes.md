# Audit 022 · Supertake's "Top takes" are the best of 1,853, all on simulated money, and one sector bet fills the top two places (2026-12-01)

## Subject

[Supertake](https://supertake.com) turns a sentence about the world ("a take") into a basket of US stocks. A take runs with real money through a connected brokerage, or in Practice Mode with simulated money. Every published take has a public page showing its return since the record began, and the home page shows five "Top takes" with their returns.

A board like this is a best-of-N: the more takes there are, the higher the top five will be by chance alone. This audit asks:

- how many takes the top five were picked from, and what the rest look like;
- whether any of the five beats random baskets of the same shape, built from the same names over the same days, by more than the best of that many would by chance.

## Three inputs

| Input | Value |
|---|---|
| Knowledge cutoff | Not used: no backtest. Returns are shown by the platform, from each take's start |
| Window | Each take from its "since" date (most late September to November 2026) to the close of 2026-11-30 |
| Attempts | N = 1,853 takes with a shown return, out of 1,950 in the sitemap. **Pre-registered** locally before the full fetch and before any price data, with the MD5 recorded ([test, results and deviations](../data/supertake/PREREG.md)). Not published before the run |

Record level: **L2** for the board (all five are Practice: simulated money); the 298 Real money takes are L3 (figures from the platform's own pages).

## Finding

**The top five are the best of 1,853 takes, and all five are on simulated money.** The typical take is down: median −2.8%, 38% above zero, about half above SPY over the same days. The board's two leaders are one bet on IT services and government consulting, sharing 10 tickers.

**The pre-registered test cleared the board's #1, and the prediction that none would clear was wrong.** A check run afterwards shows that test is too generous to theme baskets. Against how far real takes actually spread, #1 is unremarkable for a set of 1,853.

**1. Of how many is the board the best (pre-registered).**

- N = 1,853: 1,555 Practice, 298 Real money.
- Median shown return −2.8%; 38.3% above zero; 50.6% above SPY over the same days.
- By shown return, the board's five rank 1, 2, 12, 3 and 4 in the set.
  - The board's #3 showed +18.4% on the home page before the open, and +15.3% on its own page at 16:52 UTC.
  - Pages were read hours apart, during trading. So "not a plain sort" cannot be told apart from "a sort at a different moment".
- Takes that began within three days of a board take: 488 to 568 of them, median −5.55% to −5.9%, about a third above zero. SPY over the same days fell about 4%.

**2. Better than random baskets of the same shape (pre-registered).** For each board take there were 200,000 random baskets, each with:

- the same baskets, weights and cash;
- tickers drawn from the 2,405 that takes hold;
- the same start date.

Each board take's return was first recomputed from its page's holdings; all five match within 5 points.

| Board # | Theme (holdings) | Shown | Random baskets at or above | p | Clears 1.23 × 10⁻⁵ (best of 1,853) |
|---|---|---|---|---|---|
| 1 | IT services, government consulting (18 names) | 26.3% | 0 of 200,000 | 5.0 × 10⁻⁶ | yes |
| 2 | Consulting (16 names, 10 shared with #1) | 21.9% | 2 | 1.5 × 10⁻⁵ | no |
| 3 | AAPL, SOXS (3× inverse semiconductors), 45% cash | 15.3% | 4,564 | 0.023 | no |
| 4 | Beverages, nutrition (15 names) | 17.8% | 64 | 3.2 × 10⁻⁴ | no |
| 5 | Restaurants, food distribution (17 names) | 16.9% | 45 | 2.3 × 10⁻⁴ | no |

The prediction written before any price was fetched was that none would clear. **It was wrong for #1.**

**3. The test is too generous (post hoc).** The same random-basket test was run for every take whose tickers all have prices (1,683 takes). If takes behaved like random baskets, about 2.5% would land in each 2.5% tail. Instead:

- 15.3% land above the upper tail, and 19.1% below the lower tail.
- Measured against their own random baskets, takes spread 2.27 times as widely as the test assumes.
- More takes are unusually bad than unusually good.

A take built on one theme holds names that move together; random draws from 2,405 tickers do not. So the pre-registered test makes every take look rarer than it is, in both directions.

Against the actual spread of takes:
- #1 is 27th of 1,683, not 1st.
- After rescaling, its one-sided p is about 0.005, against a bar of 1.23 × 10⁻⁵.

**4. Copies (secondary, descriptive).**
- The top 10% of takes by shown return hold 47% of all 680 copies. The rank correlation between copies and return is 0.17.
- 248 copies can be matched to their original. The median copy is 4.65 points behind its original and started a median 32.5 days later.
- The original's page shows its return since its own start, including the weeks before a copy existed; a copy earns only what comes after.

## What this does not show

- **Skill over a longer period.** Most takes are two months old or less.
- **Real fills.** The board's five are simulated; Real money figures come from the page, not brokerage records. 31 of 298 Real money takes show their return "after money added", and the page does not say whether that is time-weighted.
- **Whether a sector-matched null would clear #1.** The post-hoc check rescales by the spread of real takes. It does not build random baskets inside the same industry, which would need sector data this audit did not fetch.
- **Holdings over time.** Only holdings at the time of reading are visible. All five recompute within 5 points, so the board's numbers are consistent with buy-and-hold of what the page shows.

## How this was read

Supertake's terms prohibit scraping and data mining; its `robots.txt` allows all paths. The owner of this audit decided to proceed with a single rate-limited read of public pages (one request per 2 s, identified user agent). Raw pages are not republished. The repository holds one summary row per take, keyed by take id, without user handles.

## Sources

- Pre-registration, results and deviations: [`docs/data/supertake/PREREG.md`](../data/supertake/PREREG.md).
- Pre-registered numbers: [`results.json`](../data/supertake/2026-12-01/results.json). Post-hoc check: [`posthoc.json`](../data/supertake/2026-12-01/posthoc.json).
- Scripts: `tools/supertake_fetch.py`, `tools/supertake_board.py`, `tools/supertake_posthoc.py`.
- Data sources:
  - supertake.com home page, sitemap and 1,950 take pages, fetched 2026-12-01 13:57–17:59 UTC;
  - Yahoo Finance daily chart API (adjusted close), fetched 2026-12-01.

Not investment advice. This audit reports what the record can and cannot support.
