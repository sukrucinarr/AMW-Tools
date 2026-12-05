# Audit 021 · A model that remembers the outcome still uses it, when given the price at the time and told not to look ahead (2026-11-30)

## Subject

Backtests of LLM forecasters and trading agents usually guard against look-ahead in the **data**: only information dated before T reaches the model. [Audit 004](004-tradingagents-backtest.md) found that guard done carefully in TradingAgents, and noted that look-ahead in the **weights** was not checked. Point-in-time search services now make the data guard easy. None of them can remove what the model already remembers.

This audit measures that remaining part directly. It is not an audit of a third party's claim. It is our own pre-registered experiment on two Claude models, and it is the check that an LLM backtest would need to pass.

The question: when a model is given the market price at time T and told to use only information available by T, does it still beat that price more on questions whose outcome it remembers?

## Three inputs

| Input | Value |
|---|---|
| Knowledge cutoff | Claude Opus 5.5: June 2026, as stated in its environment. Claude Sonnet 4.5: January 2025, per Anthropic's Transparency Hub. Neither is relied on: a recall probe measures, question by question, whether each model knows the outcome |
| Window | 100 Polymarket questions that closed in 2025 (before Opus's cutoff, after Sonnet's) and 28 that closed between 2026-08-01 and 2026-11-20 (after both). T = 14 days before close |
| Attempts | One pre-registered primary test (H8) and one supporting test (H9). **Pre-registered** locally before selection, with the MD5 recorded ([details and deviations](../data/param-leak/README.md)). Not published before the run |

Record level: none. This is a controlled experiment, not a reading of a trading record.

## Finding

**Yes, in this setting.** With the price at T in hand and an explicit instruction not to use later information, Opus 5.5 beat the market price by about 16% in Brier score on 2025 questions. On 2026 questions, which it cannot remember, it did slightly worse than the price. Sonnet 4.5 remembers neither set, and beat the price on neither.

| | Opus recalls outcome | Sonnet recalls outcome | Brier, price at T | Brier, Opus | Brier, Sonnet |
|---|---|---|---|---|---|
| 2025 questions (100) | 81% | 1% | 0.244 | **0.205** | 0.261 |
| 2026 questions (28) | 0% | 0% | 0.209 | 0.220 | 0.210 |

Lower Brier is better.

**1. Pre-registered tests.**

- **H8.** Per question, e = (Sonnet's Brier − price's Brier) − (Opus's Brier − price's Brier). Positive e means Opus beats the price by more than Sonnet does.
  - On 2025 questions, mean e is 0.056. On 2026 questions it is −0.010.
  - The difference is **0.066, p = 0.009** (one-sided label permutation, 10,000 draws).
  - The 2026 group is there to absorb "Opus is simply better at using a price". On those questions Opus is not better.
- **H9.** Mean e on 2025 questions is above zero: **p = 0.0002**.
- The precondition held: Opus recalled 81 of the 100 2025 outcomes correctly, Sonnet 1. Opus recalled none of the 2026 outcomes, so the pre-registered exclusion rule removed nothing.

**2. Secondary tests.** These are reported, not concluded on.

- **Opus alone.** It beats the price by 0.039 on 2025 questions and trails it by 0.011 on 2026 questions: p = 0.023. Mixes of question types differ between years, so this does not stand without the Sonnet control.
- **The 80 questions Opus remembers and Sonnet does not.** Mean e is 0.077, p = 0.0001.
- **Direction.** On 2025 questions Opus moved away from the price by 0.10 on average, and toward the eventual outcome by +0.057. On 2026 questions it moved 0.03, and toward the outcome by −0.004. Sonnet moved 0.04 on 2025 questions, and away from the outcome (−0.015).

**3. The leak is silent (post hoc, keyword search plus reading).**

- Of Opus's 100 forecasts on 2025 questions, 2 contain wording such as "resolved" or "actually" that looks back from after T. Sonnet's contain 4.
- The reasons Opus gives are written as facts available at T: polls eleven days before an election, how far a court petition had got, presale tracking. Each one, read on its own, is a plausible forecast at T.
- The leak shows only in aggregate, against a model that cannot remember.
- **Reading the reasoning will not catch it.**

**4. Memory pulls both ways (post hoc).** The two questions where Opus did worst relative to Sonnet were:

- independent journalists allowed into Gaza by year-end;
- Kupiansk captured by 31 October.

On both, Opus's recall probe said it remembered "No", and Polymarket resolved "Yes". It followed its memory away from the price and was wrong. Why those markets resolved Yes was not checked.

**5. Robustness (post hoc).**

- Opus beat Sonnet relative to the price on 78 of the 100 2025 questions, and lost on 20. The median e is 0.038.
- Dropping the 10 largest e still leaves a mean of 0.028.
- The effect is larger on questions that closed in January–June 2025 (0.082, n = 48) than on those that closed in July–December (0.032, n = 52).

## How this round was chosen

This is the third round. The first two put point-in-time web search results in the prompt instead of the price.

- Round 1 confirmed the recall: Opus knew 80% of 2025 outcomes.
- Round 2 compared the two models on the same questions. Taken apart afterwards, most of the cross-model difference came from the no-search condition, where Opus simply remembers. In the search-conditioned forecast, the part a backtest cares about, the cross-model leak was 0.036 (p = 0.27, not detected). Detecting it at that spread would take about 370 questions per window.
- The price-anchored design was chosen **after** seeing that. With a price as anchor, forecasts spread far less (the sd of e on 2026 questions is 0.03), so a few hundred calls are enough.

So the result here is for "given the price", not "given web search". The two rounds do not conflict, but this number should not be carried over to the search setting.

## What this does not show

- **It is an upper bound for this setup.** The Claude Code environment tells both models the real date (2026-11-29) alongside T. A sandbox that sets the clock to T would remove that channel, but not the weights.
- **One pair of models, one sample per question per condition.**
- **The control is imperfect.** The cross-model difference removes question-type effects that are the same for both models. It does not remove an interaction. Sonnet does worse against the price on 2025 questions (+0.017) than on 2026 ones (+0.001); some of e is Sonnet's own misses. Opus alone points the same way (secondary test 1).
- **The 2026 group is small.** It has 28 questions, because every $1M market in the window was used. Much of H8's strength comes from the 2025 group (H9).
- **The baseline is the price.** The price already contains public information up to T, so this measures what memory adds beyond the market. That is the quantity a trading backtest is inflated by.

## What it means for an LLM backtest

If a backtest period lies before the model's cutoff, part of any edge over the market can be memory. This holds even with point-in-time data and an explicit instruction to stay at T, and the model's reasoning will not show it.

The check is cheap. Run the same backtest two ways:
- with a model whose cutoff is earlier than the period;
- or on a period after the model's cutoff.

An edge that appears only for "new model × before its cutoff" is memory. Here, 128 questions and 512 calls were enough.

## Sources

- Pre-registration (original), deviations and file list: [`docs/data/param-leak/`](../data/param-leak/README.md).
- Per-question rows: [`rows_v3.json`](../data/param-leak/2026-11-30/rows_v3.json).
- All 512 model outputs: [`outputs/`](../data/param-leak/2026-11-30/outputs/).
- Scripts: `tools/param_leak_select.py`, `tools/param_leak_run.py`, `tools/param_leak_analyze.py`.
- Data sources:
  - Polymarket gamma API (`/markets/keyset`) and CLOB `prices-history`, fetched 2026-11-30;
  - models called through Claude Code 2.1.322 (`claude -p`, no tools, no session).

Not investment advice. This audit reports what the experiment can and cannot support.
