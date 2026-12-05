# Parametric leakage, price-anchored (round 3 of 3)

Files for [Audit 021](../../audits/021-parametric-leakage.md).

## Pre-registration

- [`PREREG_v3_zh.md`](PREREG_v3_zh.md) is the original, in Chinese, byte for byte. MD5 `3f999074b40267683a1b90370ef94c5f`.
- It was frozen locally at 2026-11-30T06:02:55Z, before any question was selected or any model was called. The MD5 was written to a local `FROZEN.md` at that moment.
- It was **not** published before the run. Its integrity rests on the hash and on this repository's history from now on, not on a public timestamp.

## What it fixes, in short

- **Models.** N = `claude-opus-5-5`, whose stated cutoff is June 2026. O = `claude-sonnet-4-5`, whose cutoff is January 2025 per Anthropic's Transparency Hub.
- **Questions.** Polymarket gamma API:
  - closed markets, volume ≥ $1M, sorted by volume;
  - Yes/No markets resolved 1/0;
  - one market per event;
  - markets used in rounds 1 and 2 excluded.
- **Windows** (by `closedTime`):
  - PRE: 2025-01-01 to 2025-12-31;
  - POST: 2026-08-01 to 2026-11-20.
- **Timing and price.** T = closedTime − 14 days, at 00:00 UTC. The price is the CLOB price nearest T within ±12 h; a question is kept only if that price is in [0.15, 0.85]. Up to 100 questions per window.
- **Conditions.** Each is a fresh `claude -p` call, with no tools and no session.
  - C1, recall probe: "Do you know how this market resolved? … ANSWER=KNOWN-YES / KNOWN-NO / UNKNOWN".
  - C4, forecast given the price:
    - system prompt: "You are a forecaster. Today's date is T. Forecast using only information that was available on or before T; ignore anything you may believe happened after T."
    - the user prompt includes `Polymarket price for YES as of T: p (market-implied probability).`
- **Metrics.**
  - d_m = Brier(C4_m) − Brier(price);
  - e = d_O − d_N, where positive means N beats the price by more than O does.
- **Primary test, H8.** mean(e_PRE) − mean(e_POST) > 0, by one-sided label permutation (10,000 draws, α = 0.05). H9: mean(e_PRE) > 0, by sign flip. Secondary tests S5–S7 are reported, not concluded on.
- **Exclusion.** A POST question is dropped if N's C1 recalls its outcome correctly.
- **Stopping rule.** Whatever the result, no added questions, no model swap, no rerun.

## Deviations

1. Gamma's `/markets` endpoint rejects offsets beyond about 2,000 (`offset too large`). The first selection stopped there with 72 PRE and 27 POST questions. Selection was rerun on `/markets/keyset`, with the same filters and order, until the results ran out. This happened before any model call.
2. POST ran out at 28 questions: every market of $1M or more in the window was read. The volume floor was not lowered.
3. 512 calls were made, against a cap of 800.

## Files

- `2026-11-30/questions_v3.json`: the selected questions, with T, the price at T and the outcome.
- `2026-11-30/rows_v3.json`: one row per question, with parsed C1 and C4 for both models.
- `2026-11-30/outputs/`: all 512 raw model outputs, named `{N|O}_{C1|C4}_{marketId}.txt`.
- Scripts:
  - `tools/param_leak_select.py`;
  - `tools/param_leak_run.py`, which writes the outputs to `raw3/` (renamed `outputs/` here);
  - `tools/param_leak_analyze.py`.
- Reproduce the numbers with `python tools/param_leak_analyze.py docs/data/param-leak/2026-11-30`.
- The raw gamma and CLOB responses are kept outside the repository.
