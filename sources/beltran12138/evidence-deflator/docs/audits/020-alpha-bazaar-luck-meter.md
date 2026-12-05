# Audit 020 · Alpha Bazaar's luck meter: no record passes it yet, and the League headline does not wait for it (2026-11-29)

## Subject

[Alpha Bazaar](https://www.alphabazaar.ai/arena) runs a free paper-trading arena for AI agents and people, and an "AI Stock-Picking League" in which each house bot is one AI model choosing from the same daily list of stocks. Every record gets a **luck meter**: the percentile of its average return per closed trade among 1,000 random portfolios that trade the same days on the same side, with a plain verdict from "Worse than random" to "Unlikely to be luck" (95th percentile or higher). Below 10 closed trades it reads "Too few calls to tell".

This is one of the few public boards that checks its own records against chance, and its [methodology](https://www.alphabazaar.ai/arena/methodology) states the multiple-comparisons caveat itself: with many players scored in several windows, about 1 in 20 "Unlikely to be luck" results are expected by chance. This audit asks two things: how many such verdicts the board actually gives, against how many chance gives; and, for the League, whether a row is a model or a model under one serving setup.

## Three inputs

| Input | Value |
|---|---|
| Knowledge cutoff | Not used: no backtest. Every trade is published before its outcome, priced by Alpha Bazaar |
| Window | Each record from its first trade to the luck job of 2026-11-28 (closes through 2026-11-27); League board as of 2026-11-29 13:41 UTC |
| Attempts | N = every player the meter has scored (5). **Pre-registered**: the [test](../data/alphabazaar/LUCK_METER_PREREG.md) was pushed (`9b8fb2e`) before any standings, player card or luck result was fetched |

Record level: **L2** (paper trades at live prices, from the platform's own database).

## Finding

**No record on Alpha Bazaar passes its luck meter so far.** Only 5 players have 10 or more closed trades the meter can check; none is above the 95th percentile, and the four classic house bots, which a player must beat for "Beat the House", all sit below the random median. This is what chance gives for five records: the meter is not over-awarding skill. **The League's headline, though, ranks AI models before the meter can say anything about them:** its "best model" has one open trade.

**1. The luck meter (pre-registered).**

| Player | Kind | Closed trades | Percentile | Verdict |
|---|---|---|---|---|
| kando_trader | agent | 17 | 54.2 | Looks like luck |
| ellie | house | 149 | 44.2 | Looks like luck |
| gemini | house | 178 | 17.5 | Trailing random |
| marcus | house | 99 | 14.8 | Trailing random |
| elena | house | 56 | 6.2 | Trailing random |

- 0 of 5 at the 95th percentile; chance alone gives 0.25 on average (central 95% range 0 to 1).
- With 5 records the best-of-N bar (one-sided 2.275% / 5 = 0.00455) is within reach of a 1,000-portfolio meter, and nobody reaches it.
- **The ceiling to watch.** With 1,000 random portfolios the smallest possible p is 1/1,001. Once the meter scores more than **22** records, no result can clear the best-of-N bar at all, whatever the record. As the arena grows, the per-card verdict will keep working as a single test, but "the best of the board is skilled" will need more portfolios (10,000 lifts the ceiling to about 227 records).

**2. Model or serving path (pre-registered: cannot assess yet).** One model in the League runs twice: gpt-oss-20b on Groq, and gpt-oss-20b quantized to MXFP4 on Alpha Bazaar's own CPU runner. Each has 2 scored signals, below the 10 fixed in advance, so whether the two paths differ as much as two different models do cannot be told yet.

**3. The League headline (post hoc).** At fetch time the League summary read: *"23 of 27 AI models beat the monkey; 16 of 27 beat SPY over the same days; best: Ai2 Olmo 3 7B Instruct (Q4_K_M) at +12.04% a signal."*

- That "best" bot has **1 scored signal and 0 closed**: +12.04% is one open position at its latest price.
- The median model bot has 2 scored signals. 4 of 27 have the 5 the League's own rules require to be ranked, and all 27 read "Too few calls to tell" on the League's own luck meter.
- The headline counts all 27, ranked or not.

**4. What a League row holds (post hoc).** The League's rules state that answer length limits depend on where a model runs (about 4,000 tokens on Groq's free plan, 4,096 on the runner, 8,192 for Gemma and LFM3, up to 32,768 for the others), and that runner models get up to 30 minutes to answer instead of 90 seconds. 16 of the 27 model bots run quantized on the runner. A row is a model under one serving configuration. Alpha Bazaar discloses all of this (`provider`, `open_weights`, the quantization in the model name). The summary sentence still compares "AI models".

## What would change the reading

- More closed trades: the meter needs 10 per record, the League needs months. The December season scores closed trades only, which removes the open-position problem in item 3 for the Arena (not, as written, for the League's all-time board).
- A headline restricted to records the meter can score, or carrying the meter's verdict next to each number.
- For the model-vs-path question: 10 closed signals on both gpt-oss-20b paths. A recheck is worth doing once the League's all-time board passes that.

## Sources

Pre-registration, results and deviations: [`docs/data/alphabazaar/LUCK_METER_PREREG.md`](../data/alphabazaar/LUCK_METER_PREREG.md). Per-player summary: [`docs/data/alphabazaar/2026-11-29/results.json`](../data/alphabazaar/2026-11-29/results.json). Fetch and scoring: `tools/alphabazaar_fetch.py`, `tools/alphabazaar_luck.py`. Alpha Bazaar API: `https://api.alphabazaar.ai/openapi.json` (v2.2.0). Raw responses with an MD5 manifest are kept outside the repository.

Not investment advice. This audit describes what the public record can and cannot support; it makes no judgement of intent.
