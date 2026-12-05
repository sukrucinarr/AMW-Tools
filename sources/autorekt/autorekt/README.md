# autorekt

English | [简体中文](README.zh-CN.md)

**Make your AI a Wall Street analyst.**

Models are already geniuses in a data center. In markets, what holds them back is what they can see.
autorekt hands your agent the whole tape: prices across every asset class, dollar liquidity and
offshore funding, credit down to individual bonds, swap spreads, positioning, options gamma,
on-chain flows, China's money markets, prediction-market odds, news and the macro calendar, as
compact text it can read. So you and your agent can follow global capital as it moves, and get
woken when something happens.

<details>
<summary>The briefing an agent reads before it forms a view (<code>autorekt show</code>, full output)</summary>

```
$ autorekt show
briefing  2026-12-04 04:45 UTC  — numbers first; interpret with the caveats at the end

## 1. Cross-asset
id        last  1h      day      5d       30d      trend                     flags
BTC      51859  -0.33%  -11.89%  -12.54%  -35.55%  ▆▇▇▇▆▇▇▇▇▆▇▇██▇▇▇▇▆▆▂▃▂▁  below 20d low
ETH     1581.1  -0.48%  -4.35%   -3.74%   -34.76%  ▆▆▆▅▄▆▅▇▆▅▆██▇▆▇▆▇▆▆▁▄▅▃  below 20d low
SOL      67.71  -0.51%  -4.50%   -3.73%   -29.14%  ▆▆▆▅▅▇▆▇▇▆▇███▇▇▇▇▆▆▁▄▅▃  below 20d low
HYPE     63.12  -0.46%  -1.87%   +1.45%   -24.66%  ▃▃▃▃▂▅▄▆▆▄▆██▇▆▆▅▆▅▄▁▅▅▃
SPX     7406.0  +0.10%  +0.06%   +1.49%   -2.15%   █▅▅▇▆▇▇▇▇▆▅▅▅▃▁▄▄▃▄▅▅▅▅▅  7h old, market closed, may be delayed
NDX      27611  +0.05%  +0.89%   +3.31%   -2.02%   █▅▅▇▆█▇█▇▆▅▅▅▃▁▅▃▃▄▅▆▆▆▆  6h old, market closed, may be delayed
ES      7348.2  +0.09%  -0.91%   +0.55%   -4.82%   ▃▃▂▁▂▄▅▆▇▆▇▇▇██▇▇███▇██▆  10m old, may be delayed
NQ       27174  +0.22%  -1.74%   +1.53%   -4.88%   ▃▃▂▁▂▃▄▆▆▅▆▇▆▇█▇▇▇▇█▇██▆  10m old, may be delayed
VIX      18.46  +0.05   +0.08    -5.35    -2.37    ▄▄▄█▅▄▄▄▄▅▄▄▃▃▃▂▂▂▁▁▁▂▁▁  7h old, market closed, may be delayed
MOVE     92.72  +1.01   +3.29    -2.57    -7.25    ▆▃▆▃▁▃▄▅▅▆▇▅▃▆█▆▅▅▄▄▂▂▂▃  7h old, market closed, may be delayed
US10Y   5.0760  +0bp    -0bp     +14bp    +12bp    ▃▁▂▂▅▅▅▇██▇▇▇▆▄▄▃▁▄▄▆▇▆▇  8h old, market closed, may be delayed
DXY     105.11  +0.05%  +0.07%   +1.02%   +3.55%   ▂▃▃▁▁▂▃▃▄▅▅▅▄▆▆▆▆▇▇█▇███  10m old, above 20d high
USDJPY  160.84  +0.02%  +0.16%   +0.83%   +1.56%   ▁▁▁▁▂▂▂▂▂▂▂▃▃▅▆▆█▆▅▆▅▆▆▆
GOLD    3707.5  -0.17%  -1.68%   +1.06%   -8.97%   ▂▂▁▁▂▃▅▆▆▅▅▅▅▆▄▄▅▅▆▆███▆  10m old, may be delayed
SILVER   44.58  -0.21%  -2.94%   +2.00%   -14.48%  ▂▂▁▁▁▃▅▆▆▅▅▅▆▅▅▄▅▆▆▇██▇▆  10m old, may be delayed
COPPER  5.5740  -0.02%  -0.78%   -0.47%   -12.95%  ▂▃▂▁▂▃▆▆▇▅▅▅▆▇▆▆▇▇▇████▆  10m old, may be delayed
WTI      83.55  -0.12%  -0.96%   +0.61%   -5.19%   ▁▂▁▂▄▅▄▄▄▅▃▄▄▇▇▇███▇▆▆▅▄  10m old, may be delayed
HYG      76.33  -0.02%  -0.00%   -0.47%   -0.84%   █▇▇█▆▇▆▅▅▄▄▄▃▂▂▃▂▃▃▄▁▂▁▂  7h old, market closed
NIKKEI   60474  +0.38%  -1.84%   +2.99%   -2.76%   ▂▂▄▆▇██▇▅▄▄▅▁▃▂▁▂▃▅▆▇▇█▆  15m old, may be delayed
HSI      22400  -0.09%  -0.61%   -1.30%   -6.35%   ███▇▇▆▅▆▅▄▃▂▁▂▁▁▂▂▃▃▃▃▂▂  40m old, may be delayed
DAX      25813  +0.05%  +0.00%   +1.50%   -0.20%   ████▇▅▅▄▁▁▁▂▂▁▂▂▃▃▃▃▃▄▄▄  11h old, market closed, may be delayed
FNG     6.0000  -       -7.00    -5.00    -28.00   █▅▄▅▅▅▅▂▂▂▂▂▂▂▂▂▂▂▂▂▃▂▂▁  4h old, extreme fear
CNNFNG   47.17  -       +0.00    +17.71   +23.63   ▅▅▆▄▃▃▅▄▅▆▆▆▅▄▅▂▂▁▃▅▅▅▇█  4h old, neutral
DVOL     77.13  +0.73   +26.91   +22.43   +39.07   ▃▃▃▃▃▃▃▃▂▂▂▂▁▁▁▁▁▁▂▂▇▅▇█  45m old, above 20d high, 1 bar(s) span more than 8x the median range
top movers (day): BTC -11.89%, SOL -4.50%, ETH -4.35%, SILVER -2.94%, HYPE -1.87%, NIKKEI -1.84%

## 2. Volatility & sentiment
id                           last     1h     day      5d     30d  trend                     flags
VIX1D                       15.13  +0.50   +1.74  -10.42   -8.09  ▄▇▆▃▂▁▁▃▃▄▅▄▅▆▅▆▅█▅▂▂▁▂▂  7h old, market closed, may be delayed
VIX9D                       17.99  -0.38   +0.23   -6.11   -3.97  ▆█▅▃▃▁▁▃▁▅▆▅▆█▇▇▆▇▅▄▃▂▂▂  7h old, market closed, may be delayed
VIX                         18.46  +0.05   +0.08   -5.35   -2.37  ▄▄▄█▅▄▄▄▄▅▄▄▃▃▃▂▂▂▁▁▁▂▁▁  7h old, market closed, may be delayed
VIX3M                       20.31  -0.29   +0.06   -3.51   -0.96  ▄▆▄▃▃▁▁▂▂▄▆▅▆█▆▆▆▆▅▄▂▂▂▂  7h old, market closed, may be delayed
VVIX                        88.18  -2.02   +1.23  -19.66  -19.22  ▆█▆▃▃▂▁▃▃▅▆▅▆▇▅▅▅▅▄▃▁▁▁▁  7h old, market closed, may be delayed
MOVE                        92.72  +1.01   +3.29   -2.57   -7.25  ▆▃▆▃▁▃▄▅▅▆▇▅▃▆█▆▅▅▄▄▂▂▂▃  7h old, market closed, may be delayed
OVX                         41.76  -7.43   -1.11   -7.43  -19.93  ▇▆▆▇▆▇███▇▇▇▇▄▄▄▄▄▃▄▄▅▄▁  7h old, market closed, may be delayed, below 20d low, 1h move z-8.6
DVOL                        77.13  +0.73  +26.91  +22.43  +39.07  ▃▃▃▃▃▃▃▃▂▂▂▂▁▁▁▁▁▁▂▂▇▅▇█  45m old, above 20d high, 1 bar(s) span more than 8x the median range
CNNFNG                      47.17      -   +0.00  +17.71  +23.63  ▅▅▆▄▃▃▅▄▅▆▆▆▅▄▅▂▂▁▃▅▅▅▇█  4h old, neutral
FNG                        6.0000      -   -7.00   -5.00  -28.00  █▅▄▅▅▅▅▂▂▂▂▂▂▂▂▂▂▂▂▂▃▂▂▁  4h old, extreme fear
SPX_GEX                    -44.45      -   +0.00       -       -  ▄                         current chain, ~15m delayed; history via the daemon's record config, USD bn per 1% move
cboe:SPX#skew_25d          5.4200      -   +0.00       -       -  ▄                         current chain, ~15m delayed; history via the daemon's record config
cboe:SPX#put_call_volume   1.0813      -   +0.00       -       -  ▄                         current chain, ~15m delayed; history via the daemon's record config
cboe:SPX#zero_dte_pct       74.34      -   +0.00       -       -  ▄                         current chain, ~15m delayed; history via the daemon's record config
COR1M                       11.36  -0.32       -   -8.60       -  ▄▅▄▂▂▁▁▂▂▃▄▄▆█▆▆▆▆▅▄▃▂▂▂  7h old, market closed, may be delayed
DSPX                        39.01  +0.17   +1.10   -2.34   +1.57  ▁▄▃▃▃▂▃▃▂▄▅▃▁▂▆▄▆█▅▃▁▁▃▃  7h old, market closed, may be delayed
NYSE_AD                   -358.00      -       -       -       -  ▄                         28h old, expr
VIX curve: 9D 17.99 / 30D 18.46 / 3M 20.31 → contango (normal)
SPX dealer gamma -44.5 $bn per 1% move → dealers amplify moves

## 3. Dollar liquidity (NY Fed same day; FRED, DTCC and Treasury lag 1-5 days)
nyfed:SOFR - fred:IORB               +0.090  (1w ago +0.080)  ▃▄▄▄▄▄▃▁▁▁▂▂▂▃▂▃▃▄▄▆▆█▆▆  repo above IORB: reserves tight  [4h old]
nyfed:SOFR#p99 - fred:IORB           +0.170  (1w ago +0.180)  ▃▄▅▅▅▄▃▂▁▂▂▂▂▃▂▃▃▄▅▇▇█▇▇  repo above IORB: reserves tight  [4h old]
(dtcc:SOFR10Y - fred:DGS10) * 100    -38.865  (1w ago -41.620)  ▆▄██▇▃▂▂█▁▆▅  swap spread, bp: more negative = dealers' balance sheets strained by Treasury supply  [28h old]
(dtcc:SOFR30Y - fred:DGS30) * 100    -62.920  (1w ago -66.950)  ▅▇█▆▇▁▂▂█▅▇▇  swap spread, bp: more negative = dealers' balance sheets strained by Treasury supply  [28h old]
id                   last  1h  day      5d       30d      trend                     flags
SRF                1.0100   -  -1.6bn   -22.1bn  +1.0bn   ▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▅█▇▁  28h old, as of 2026-12-03, daily, same day, USD bn
RRP               0.94000   -  +0.1bn   +0.6bn   +0.5bn   ▁▁▁▁▁▁█▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▂▂  28h old, as of 2026-12-03, daily, FRED updated 2026-12-03, USD bn
RESERVES          2905422   -  -1.97%   -1.97%   +0.40%   ▇█▆▆▅▃▃█▆▄▄▂▂▁▄▂▃▅▅▁▂▃▃▁  2d 4h old, as of 2026-12-02, weekly, ending wednesday, FRED updated 2026-12-03, USD mn
TGA                944.66   -  +2.6bn   -20.9bn  +13.9bn  ▅▄▄▇█▆▇▃▃▃▃▃▂▃▃▃▁▁▁▄▃▄▇▄  2d 4h old, as of 2026-12-02, daily, one business day behind, USD bn
DEALER_UST         520028   -  +14.84%  +14.84%  +26.27%  ▄▄▅▂▃▃▁▄▅▄▄█              9d 4h old, as of 2026-11-25, weekly, about ten days behind, USD mn
SOMA               6359.8   -  +3.5bn   +3.5bn   +3.9bn   ▃▅█▇▁▂██▁▄                2d 4h old, as of 2026-12-02, weekly (Wednesday), same week, USD bn
RESERVE_MGMT       1.7560   -  -1.8bn   -1.8bn   -0.1bn   █▂█▁▇▁▇▇▁▇▇▁              28h old, as of 2026-12-03, one point per operation, same day, USD bn
DISCOUNT_WINDOW    9125.0   -  +2.69%   +2.69%   -4.33%   ▂▂▃▃▄▄▄▁▁▃▂▁▁▂▂▃▅▇█▆▆▆▆▆  2d 4h old, as of 2026-12-02, weekly, as of wednesday, FRED updated 2026-12-03, USD mn
MMF                8473.4   -  +76.6bn  +76.6bn  +76.6bn  ▁▁▁▂▃▃▄▄▄▄▄▄▅▅▆▇▇▇▇█████  34d old, as of 2026-10-31, monthly, month-end, about two weeks after the month ends, USD bn
FXSWAP            0.12100   -  +0.0bn   +0.0bn   -0.0bn   ▆▆▆████████▅▅▅▅▅▅▅▅▁▁▁▁▁  4h old, as of 2026-12-04, outstanding each weekday, posted on settlement day; non-zero = a central bank is borrowing dollars, USD bn
FED_SWAPS          118.00   -  -18.62%  -18.62%  -24.36%  ▂▁▂▁▂▁▆▃█▃▃▃▃▃▃▂▅▅▅▄▄▄▄▃  2d 4h old, as of 2026-12-02, weekly, as of wednesday, FRED updated 2026-12-03, USD mn
USD_OP             107.00   -  -10.00   -10.00   -57.00   ▁▂▃▂▁▅▄█▃▃▃▃▃▃▂▅▅▅▄▄▄▄▃▃  2d 4h old, as of 2026-12-02, one point per operation (weekly), same day, USD mn
XCCY_JPY5Y         -26.25   -  +0.25    +0.25    -        ▃▇▇▄█▁▃▄▃▃▄▇              28h old, as of 2026-12-03, bp, spread on the JPY leg, more negative = offshore dollars scarcer; daily median of spot-starting trades, previous business day; empty on days with fewer than 3 trades
XCCY_EUR5Y        -2.3750   -  +0.19    +1.25    -        ▁▂▃▂▄▅▃▃▄▆▇█              28h old, as of 2026-12-03, bp, spread on the EUR leg, more negative = offshore dollars scarcer; daily median of spot-starting trades, previous business day; empty on days with fewer than 3 trades
SOFR5Y5Y           4.7570   -  -0bp     +13bp    -        █▆▆▄▄▂▁▂▃▄▆▆              28h old, as of 2026-12-03, %, daily median of reported forward-starting trades, previous business day; thin: empty on days with fewer than 2 trades
SWAP10Y#trades     104.00   -  +0.00    +15.00   -        ▅▁▃█▁▃▇▂▃█▃▃              28h old, number of reported trades, previous business day
NFCI             -0.40700   -  +0.01    +0.01    +0.06    ▃▃▃▃▃▃▃▂▂▂▁▁▁▁▁▂▃▃▄▅▆▆▇█  7d 4h old, as of 2026-11-27, weekly, ending friday, FRED updated 2026-12-02
STABLES              279B   -  -0.29%   -0.46%   -4.48%   █▇▇▇▆▆▆▅▅▅▄▄▃▂▂▃▂▂▂▂▂▁▂▁  4h old, daily, USD

## 4. Credit (FRED OAS one business day behind; TRACE bonds as reported; BDC NAV quarterly, 4-6 weeks late)
id                           last  1h      day     5d      30d     trend                     flags
HYOAS                      3.4800  -       -3bp    -20bp   +5bp    ▄▄▃▁▂▄▄▃▅▄▃▃▂▂▃▅▅█▆██▇▆▅  2d 4h old, as of 2026-12-02, daily, close, FRED updated 2026-12-03
IGOAS                     0.94000  -       -1bp    -3bp    +0bp    ▃▄▃▁▃▅▅▄▅▅▄▃▃▃▃▅▅▇▇██▇▆▅  2d 4h old, as of 2026-12-02, daily, close, FRED updated 2026-12-03
CCC_BB_BP                  1142.0  -0.44%  -0.44%  -4.03%  +2.61%  ▁▁▁▁▁▁▂▂▂▂▂▃▃▃▃▄▅▆▇▇▇▇█▇  2d 4h old, expr, distress concentrated in CCCs
HYG                         76.33  -0.02%  -0.00%  -0.47%  -0.84%  █▇▇█▆▇▆▅▅▄▄▄▃▂▂▃▂▃▃▄▁▂▁▂  7h old, market closed
BKLN                        20.51  +0.02%  +0.05%  +0.42%  +0.39%  █▄▃▇▆██▇▇▆▇▇▇▆▄▄▄▁▃▅▅▆▆▆  7h old, market closed
BIZD                        12.32  +0.49%  +0.16%  -1.28%  -0.65%  █▆▇██▇▆▆▆▅▄▄▂▃▁▃▄▅▆▅▅▄▃▅  7h old, market closed
KRE                         67.02  +0.09%  -2.09%  -4.64%  -8.04%  █▆▆█▇▇▆▆▆▆▅▅▄▄▃▄▄▄▄▄▃▃▁▁  7h old, market closed, below 20d low
CRWV32                      78.62  -0.63%  -0.07%  +5.65%  -1.68%  ▅▅▆▆▇██▆▆▆▆▆▅▃▆▃▁▂▃▄▆▅▅▅  7h old, last yield 15.44%, last trade 16:07 ET, $1mm+ par, 22 trades today, $13.7mm+ par, COREWEAVE INC 9.625% 2032-07-15, high yield (HY), TRACE trades; price per 100 par, volume par $mm (1MM+/5MM+ prints at the cap)
CRWV32#yield                15.46  +20bp   -5bp    -136bp  +36bp   ▄▄▃▃▂▁▁▃▃▂▃▃▄▅▃▆█▇▆▅▄▄▄▄  7h old, COREWEAVE INC 9.625% 2032-07-15, high yield (HY), TRACE trades; price per 100 par, volume par $mm (1MM+/5MM+ prints at the cap), yield above 15%
OWL                         10.09  +0.20%  +4.67%  +7.68%  -2.32%  █▅▅▇▇▇▅▅▅▃▃▃▃▁▁▂▂▃▃▄▄▄▅▆  7h old, market closed
finra:KRE#short_interest    72.6M  -       +0.00%  +0.60%  +8.34%  ▃▃▃▅▄▄▄▁▂▄▄▆▄▄▅▄▃▃▃▄▄▆█▇  21d old, all venues, twice monthly, about eight business days behind, shares
missing  ARCC_P_NAV: sec:ARCC#nav: US filings come from the SEC, which requires contact details in each request: set sec_contact in ~/.autorekt/config.yaml
missing  OBDC_P_NAV: sec:OBDC#nav: US filings come from the SEC, which requires contact details in each request: set sec_contact in ~/.autorekt/config.yaml

## 5. Global rates, China and Hong Kong (fed funds futures = implied average rate per month; *_NEXT = OIS from the next meeting)
id                   last  1h      day     5d       30d     trend                     flags
US10Y              5.0760  +0bp    -0bp    +14bp    +12bp   ▃▁▂▂▅▅▅▇██▇▇▇▆▄▄▃▁▄▄▆▇▆▇  8h old, market closed, may be delayed
REAL10Y            2.9100  -       +3bp    +12bp    +29bp   ▅▅▂▂▂▃▂▁▂▂▁▂▅▇██▇▇▅▅▄▅▅█  2d 4h old, as of 2026-12-02, daily, FRED updated 2026-12-03
BE10Y              2.1300  -       -3bp    -2bp     -17bp   █▆▇▇█▇▇▆▅▄▄▃▄▄▃▃▂▂▁▁▂▂▃▁  28h old, as of 2026-12-03, daily, FRED updated 2026-12-03
BE5Y5Y             2.1100  -       -2bp    -3bp     -10bp   █▄▄▅▆▅▅▄▅▅▃▂▃▃▂▂▁▂▁▁▂▂▃▁  28h old, as of 2026-12-03, daily, FRED updated 2026-12-03
TERMPREM10Y       0.87330  -       +3bp    -2bp     -8bp    █▇██▅▅▅▅▄▃▃▃▁▁▂▆▇▆▆▄▂▂▁▁  7d 4h old, as of 2026-11-27, daily, FRED updated 2026-12-01
SWAP10Y            4.6814  -       -1bp    +16bp    -       █▇▇▄▄▃▁▃▄▆▇▇              28h old, as of 2026-12-03, %, daily median of reported trades, previous business day; empty on days with fewer than 3 trades
SOFR10Y_ERIS       4.7075  -       -0bp    +16bp    +13bp   ▄▄▄▆▅▃▃▂▁▁▂▅▇█▇▆▆▂▃▁▃▃▆▆  28h old, as of 2026-12-03, %, par coupon at settlement, previous business day
FOMC_NEXT          4.1598  -       -1bp    +3bp     +8bp    ▂▂▁▁▁▁▆▆▆▆▅▆█████▇▇▇▇▇██  2d 4h old, as of 2026-12-02, %, last trade of the day on Bloomberg SEF, previous business day, rolls to the following meeting once a meeting has passed
ECB_NEXT           2.6945  -       +0bp    +0bp     +3bp    ▂▂▂▂▂▁▁▁▁▇▇▇▇▇▇█████████  2d 4h old, as of 2026-12-02, %, last trade of the day on Bloomberg SEF, previous business day, rolls to the following meeting once a meeting has passed
BOE_NEXT           4.2019  -       +0bp    -1bp     +22bp   ▁▁▁▁▁▁▁▁▁▂▆▇▇▇▇▇▇▇▇▇████  2d 4h old, as of 2026-12-02, %, last trade of the day on Bloomberg SEF, previous business day, rolls to the following meeting once a meeting has passed
BOJ_NEXT           1.4587  -       +2bp    +18bp    +18bp   ▁▇█                       4d 4h old, as of 2026-11-30, %, last trade of the day on Bloomberg SEF, previous business day, rolls to the following meeting once a meeting has passed, thin: days without a trade are missing
UK_OIS2Y           4.7444  -       -2bp    +6bp     +17bp   ▄▅▆▇▆▄▂▁▂▂▂▆█▇█▆▇▅▆▄▅▅▅▇  2d 4h old, as of 2026-12-02, %, fitted curve, continuously compounded, published next morning
RBA_NEXT             3.0%  -       +0.0pp  +0.0pp   -       ▁▁▁▁▁▅███▅▅▅▅▅▅           2d 4h old, as of 2026-12-02, probability 0-1, of a 25bp cut to 4.60% at the 2026-12-08 meeting, ASX 30 Day Interbank Cash Rate futures, previous business day; history kept from each day it is read
CORRA_NEXT         2.8650  -       +0bp    +5bp     +12bp   ▂▃▃▄▄▃▃▃▂▁▁▅▅▃▄▅▃▅▆▆▆▇██  28h old, as of 2026-12-03, %, 100 - settlement price, previous business day
EA10Y              3.3478  -       +0bp    +4bp     +2bp    ▆▅▅▆▅▅▄▄▂▂▁▄▅▇▇▇█▅▃▁▃▃▃▄  2d 4h old, as of 2026-12-02, %, daily, published next morning
JGB10Y             2.8100  -       +3bp    +10bp    -1bp    ██▅▅▆▆▅▆▄▁▂▅▅▇██▆▅▄▁▁▁▂▄  28h old, as of 2026-12-03, %, daily, Tokyo business days
JGB30Y             4.0390  -       +4bp    +11bp    +10bp   ▄▃▁▁▃▃▁▄▂▁▂▅▄▆▇█▆▅▅▃▂▃▃▆  28h old, as of 2026-12-03, %, daily, Tokyo business days
CGB10Y             1.5578  -       +1bp    -4bp     -6bp    ▇▇▆▆█▇▆▄▃▃▄▄▅▆▅▂▃▃▃▄▄▃▁▁  28h old, as of 2026-12-03, %, daily, after the close
CNYFIX             6.7050  -       -0.00%  -0.04%   -0.19%  ▇▇▇▅▆▆▇▇█▇█▆▆▅▄▅▄▄▃▂▂▂▂▁  4h old, as of 2026-12-04, daily, Beijing business days
CNH_FIX_GAP_PIPS  -396.30  +3.20   +62.00  +136.90  +48.40  ▄▅▃▇▃▃▂▂▂▁▁▃▇▇▇▆▆▆▅▇▅▆▅█  expr
SHIBOR3M           1.3900  -       -0bp    -1bp     -1bp    ██▇▆▇▆▅▄▅▅▅▅▅▅▅▅▅▅▅▅▅▅▃▁  4h old, as of 2026-12-04, daily, Beijing business days
CN_MARGIN          2238.1  -       +0.23%  +4.40%   -2.64%  ██▇▇▆▆▅▅▅▅▅▅▅▄▄▃▂▂▂▁▁▃▃▃  28h old, as of 2026-12-03, daily, after the close, CNY bn
SOUTHBOUND         1.2120  -       -6.29   -3.37    -22.21  ▄▄▄▄▄▄█▁▅▅▄▅▅▄▅▅▆▃▅▁▅▅▅▅  28h old, as of 2026-12-03, daily, after the close, CNY bn
FF_DEC26           4.0750  -0.06%  +0.06%  +0.49%   +1.24%  ▅▅▅▄▃▃▁▂▃▃▄▅▆▆▇▇██▇▇▇▇▇▇  1h old, expr
FF_JAN27           4.1750  -0.12%  +0.00%  +0.72%   +1.95%  ▆▅▅▅▃▃▁▃▃▃▄▆▆▆▆████▇▇▇▆▇  1h old, expr
FF_FEB27           4.3350  +0.00%  +0.00%  +1.05%   +4.46%  ▅▆▆▄▃▁▃▄▅▅▆▅▆▆▇▇█▇██████  58m old, expr

## 6. Crypto positioning (OKX perps, Deribit options, US spot ETF flows, on-chain)
id                                       last  1h       day        5d               30d  trend                     flags
BTC#funding_rate                   0.00010000  +0.37bp  +0.91bp    +0.92bp            -  ▆▇▇██▅█▇▇▄▅██▂▃▄▁▅▄▆▅▆▅█  above 20d high
BTC#open_interest                        1.9B  +0.62%   -4.04%     +2.98%       -29.48%  ▁▁▁▃▄▅▆██▇▅▃▄▅▆▅▄▅▇▄█▂▃▂  45m old
BTC#long_short_ratio                   3.8900  +0.03    +0.63      +0.76          +2.31  ▄▅▅▅▅▅▅▄▅▆▇▃▁▁▂▃▄▄▅▆▇▇██  45m old
BTC#top_long_short_ratio               2.5354  +0.06    +0.26      +0.51          +1.46  ▃▄▅▅▆▅▃▂▁▁▂▃▃▄▄▄▅▅██▇▆▇▇  45m old
BTC#taker_buy_sell_ratio              0.99072  +0.04    +0.12      +0.24          +0.05  ▄▅▄▄▄▃▆▄█▃▁▃▆▂▆▃▃▂▃▄▃▄▄▄  45m old
ETH#funding_rate                  0.000063244  -0.18bp  +0.60bp    +0.14bp            -  ▇▇▇▅█▇▁▆▇▅▆▆▅▄▂▄▅▃▄▇▄▆▅▇
deribit:BTC#skew_10pct                  24.62  -        +0.00      +0.00              -  ▄
deribit:BTC#put_call_volume            1.7616  -        +0.00      +0.00              -  ▄
CB_PREMIUM_BP                          -19.57  +1.25    -1.73      -7.87          -9.67  ████▇▆▅▆▆▇▆▇▇██▆▆▇▆▆▁▆▄▃  45m old, expr
BTC_ETF_FLOW                          -295.20  -        -485.40    +93.80       -179.60  ▁▆██▇▁▃▇▃▃▅▄▄▅▇▄▂▁▂▃▃▃▄▄  28h old, as of 2026-12-03, daily net flow, USD mn
ETH_ETF_FLOW                           -54.10  -        -45.90     +15.30        +31.20  ▃▇▄▆▃▂▂█▃▄▁▂▄▇▆▅▃▄▄▄▄▃▆▅  28h old, as of 2026-12-03, daily net flow, USD mn
BTC_VS_REALIZED_PCT                   -1.0825  -0.33    -1.85      -14.31        -50.06  ▆▇▆▆▆▇▆▇▇▆▆▇██▇▇▇▇▆▆▂▃▂▁  45m old, expr, below realized price: average holder at a loss
coinmetrics:BTC#mvrv                   1.0106  -        -0.11      -0.11          -0.43  █▇▇▇▇▆▆▅▄▄▄▃▃▂▃▃▃▃▃▃▃▃▃▁  28h old, market value / realized value: below 1 = the average coin is held at a loss, daily, previous UTC day
coinmetrics:BTC#exchange_netflow        20267  -        +15337.84  +16491.51  +14267.26  ▃▄▃▃▃▅▅▃▃▁▄▂▃▃▁▆▄▄▃▄▃▆▅█  28h old, BTC, positive = net deposits to exchanges; flash: preliminary, revised later, daily, previous UTC day, large net deposits to exchanges
bgeo:BTC#sopr                         0.98540  -        -0.01      -0.01          -0.02  ▆▆█▇██▇▆▇▆▆▅▄▅▄▅▃▄▁▇▄▄▃▄  7d 4h old, daily, 7 days delayed, coins moving at a loss
bgeo:BTC#nupl                         0.11610  -        -0.01      -0.02          -0.22  ▇▇▇▇▇█▇▇▇▇▆▆▅▃▃▃▃▂▁▂▂▂▂▂  7d 4h old, daily, 7 days delayed
deribit:BTC#max_pain                    60000  -        +0.00      +0.00              -  ▄                         USD, nearest expiry (08:00 UTC), current
deribit:BTC#option_oi                  442803  -        +0.00      +0.00              -  ▄                         BTC, all expiries, current
llama:PERP_OI                           13.6B  -        -3.80%     -0.03%       -23.82%  █▇▇▇▆▅▅▅▄▄▃▂▂▂▂▂▁▁▂▁▁▁▂▁  28h old, USD, previous UTC day
llama:DEX_VOLUME                        14.3B  -        +109.56%   +171.38%     +72.54%  ▆▆▃▂▄▃▃▅▅▄▃▃▄▅▄▅▃▃▂▁▂▃▃█  28h old, USD per day, previous UTC day
coingecko:BTC_TREASURY_TOTAL          1282958  -        -          -                  -  ▄                         BTC held by public companies, current

## 7. Macro and commodities (nowcasts, gas and oil stocks, gold, reserves; most lag 1-7 days)
id                       last     1h        day         5d        30d  trend                     flags
CPI_NOWCAST           0.41576      -      +0.01      +0.42      +0.19  ▅▅▅▅▅▅▅▅▄▄▄▃▃▃▃▂▂▂▂▁▁▁██  28h old, as of 2026-12-03, %, nowcast for the current month, change m/m, updated each business day
CORE_CPI_NOWCAST      0.23793      -      +0.00      +0.03      +0.03  ▃▃▃▃▃▃▃▁▁▁▁▂▂▂▂▂▂▂▂▂▂▂██  28h old, as of 2026-12-03, %, nowcast for the current month, change m/m, updated each business day
NG_STORAGE#vs_5y_avg    96.00      -      +0.00          -          -  ▄                         7d 4h old, Bcf, weekly, Thursday report
CRUDE_STOCKS#change    3.2870      -      +0.00          -          -  ▄                         7d 4h old, million barrels, weekly, Wednesday report
GLD_TONNES             1032.7      -     +0.28%     +0.47%     -0.48%  █▆▆▇▆▆▆▆▆▆▇▆▆▇█▇▅▄▂▁▁▃▂▃  28h old, as of 2026-12-03, tonnes, daily, published next morning
SGE_PREMIUM_USD        -44.57  +6.40     +63.51     -41.68     +21.41  █▄▆▄▃▄▅▃▄▅▅▅▃▃▅▅▃▂▁▅▁▁▂▄  10m old, expr, Shanghai discount unusual
GSCPI                  1.2619      -      -0.10      -0.10      -0.10  ▁▂▃▃▂▂▂▃▂▂▄▃▂▃▂▄▄▄▅█▆▆▆▆  34d old, as of 2026-10-31, monthly, standard deviations from average
nyfedres:SCE_INFL_1Y   3.9144      -      +0.01      +0.01      +0.01  ▃▂▂▂▁▂▂▃▆▆▃▃▃▄▃▅▂▂▅▅▆▆▆█  64d old, as of 2026-10-01, monthly, %
imf:COFER_USD_SHARE     56.70      -      -0.47      -0.47      -0.47  █▇██▇▆▅▅▅▄▄▆▄▅▅▄▅▄▃▃▂▁▁▁  157d old, as of 2026-06-30, %, quarterly, share of allocated reserves, about a quarter behind
mofx:INTERVENTION       18714      -  -36809.00  -28045.00  -28045.00  ▄▄▄▄▄▄▄▄▄▃▁▄▄▄▆▅▇▆▆▇▅▇█▅  123d old, as of 2026-08-03, 100 million yen, + = yen bought, only intervention days, published quarterly

## 8. Key odds
kalshi:KXFEDDECISION-26DEC  Fed decision in Dec 2026?  [vol24h 2.1M, ends 2026-12-09]
    1.0%                        Cut >25bps  bid 0.0% ask 1.0%
    1.0%                        Cut 25bps  bid 0.0% ask 1.0%
    2.0%                        Fed maintains rate  bid 1.0% ask 2.0%
   94.0%  ###################   Hike 25bps  bid 94.0% ask 95.0%
    5.0%  #                     Hike >25bps  bid 4.0% ask 5.0%

## 9. Calendar (high impact, -1d..+3d)
Thu 12-03 05:00 USD  RY earnings (Royal Bank Of Canada)  (before the open; EPS forecast $2.94; quarter Oct/2026; market cap $261bn)
Fri 12-04 13:30 CAD  Employment Change  (forecast 19.2K, previous -4.7K)
Fri 12-04 13:30 CAD  Unemployment Rate  (forecast 6.7%, previous 6.7%)
Fri 12-04 13:30 USD  Average Hourly Earnings m/m  (forecast 0.3%, previous 0.4%)
Fri 12-04 13:30 USD  Non-Farm Employment Change  (forecast 92K, previous 165K)
Fri 12-04 13:30 USD  Unemployment Rate  (forecast 4.1%, previous 4.1%)

## 10. Headlines (severity ≥2, last 12h)
12-04 04:39 !!  cnbc           India’s central bank hikes rates by a sharper-than-expected 50 basis points as inflation bites
12-04 02:32 !!  bloomberg      India Bond Traders Divided Over the Size of RBI’s Rate Hike [US10Y]
12-04 00:49 !!  bloomberg      Inflation Dip Gives Philippine Central Bank Room to Slow Hikes
12-04 00:21 !!  bloomberg      Traders Eye Jobs Data as Test for Rate Volatility And Fed Path [FED]
12-03 22:50 !!  cnbc           Trump says he received phone call from Warsh ahead of Fed meeting [FED]
12-03 22:27 !!! cointelegraph  Metaplanet expands to US and plunges 15%, Nvidia’s Chinese chips: Asia Express
12-03 21:48 !!! cnbc           Michael Saylor’s Strategy plummets as security scare sends bitcoin far below company's purchase levels [BTC]
12-03 20:36 !!! decrypt        Zcash Pumps as Bitcoin Crashes, With a Quantum-Safe Upgrade Due in Weeks [BTC]
12-03 18:49 !!! cointelegraph  Crypto stocks plunge as cybersecurity shares rally on AI security fears [SPX]
12-03 18:04 !!! decrypt        Satoshi-Era Bitcoin Stirs: Oldest-Ever Dormant Coins Move as Market Panics [BTC]
12-03 17:56 !!! theblock       ‘No need to panic’: CZ, Saylor and crypto leaders push back against post-quantum fears as bitcoin tumbles [BTC]
12-03 17:08 !!  ft             Bitcoin tumbles as NSA warning sparks crypto security fears [BTC]
12-03 16:58 !!! decrypt        Bitcoin Crashes to Two-Year Low: It’s Not Just AI and Quantum Fears [BTC]

caveats: Yahoo and Cboe are ~15m delayed; SPX gamma assumes dealers long calls and short puts; FRED lags; swap rates are medians of reported trades; crypto positioning is OKX-only; headlines are keyword-scored. Drill down with candles/metric/news --about.
```

</details>

> *autorekt* (n.): an automatic liquidation device. It hands your agent every chart, funding rate,
> credit spread and prediction market there is, so it can be wrong with unprecedented confidence.
> People used to get rekt by hand. Not financial advice; if it were, it would have a more
> reassuring name.

## Install

Give your agent this prompt:

```text
Install autorekt (https://autorekt.com, source at https://github.com/autorekt/autorekt).
1. Install the prebuilt binary: on Linux or macOS run `curl -fsSL https://autorekt.com/install.sh | sh`; on Windows run `irm https://autorekt.com/install.ps1 | iex` in PowerShell, or `curl -fsSL https://autorekt.com/install.cmd -o install.cmd && install.cmd && del install.cmd` in CMD.
2. If that fails, build from source: clone the repository, run `cargo build --release` and put the binary on PATH. Use the Rust toolchain already on this machine if it is new enough. Install a missing or outdated Rust toolchain, C compiler or other build dependency the way a person would on this system, with the official installer or the system package manager (for example rustup from https://rustup.rs, build-essential, the Xcode command line tools, Visual Studio Build Tools).
3. Debug any problem until everything works, changing the code if you must, and tell me what you changed.
4. Check it works with `autorekt show`, then learn the commands from `autorekt --help`.
```

- **Nothing leaves your machine** No account, no API keys, no telemetry. Data comes straight from the public sources, and a Cloudflare tunnel opens only when you share a page.
- **Easy to check** Every address autorekt contacts is written out in the source.
- **Audit first, if you like** The prompt below has your agent read the whole repository and report every risk before it builds. Slower, and it uses many tokens.

```text
Before installing autorekt, audit it. Clone https://github.com/autorekt/autorekt and read the whole repository: the Rust source, build scripts, the dependencies in Cargo.toml and Cargo.lock, the install scripts in site/install/ and the GitHub workflows. Find everything risky: which network addresses it contacts and what it sends; which files it reads or writes outside its own directory (~/.autorekt); which commands it runs (hooks, monitors, the downloaded cloudflared); what the local HTTP server exposes; the public tunnel; and dependencies that are unusual or unmaintained. Check in particular the claim that it never contacts a server run by its authors. Report each risk to me with its file and line, how serious it is and whether it can be turned off, then wait for my go-ahead. Then build from the audited source with `cargo build --release` (installing a Rust toolchain the usual way if needed), put the binary on PATH, and check it with `autorekt show`.
```

Agents that load skills, such as Claude Code, can also take
[skills/autorekt/SKILL.md](https://github.com/autorekt/autorekt/blob/main/skills/autorekt/SKILL.md), which tells
them when and how to reach for autorekt. autorekt observes; it never trades.

## The bottleneck is data, not intelligence

Ask a model why the market moved and it reaches for stale training data and a couple of headlines.
A good analyst does not guess. Before forming a view they check rates and funding, flows and
positioning, options and odds, and what else moved at the same time. That data is scattered
across dozens of sources, each with its own format, units and publication lag, and most of it
never makes the news.

autorekt gathers it into one consistent view built for models: exact numbers first, how fresh
every number is, and the statistics an analyst would compute anyway. Questions your agent can
answer with data instead of guesses (numbers from early November and December 2026):

- **Is dollar liquidity tightening?** Overnight repo trades 7bp above the rate the Fed pays on reserves, its 99th percentile 15bp above; 10-year swap spreads sit at −42bp; the Treasury's cash balance, the standing repo facility and primary dealer positions sit alongside. `autorekt show liquidity`
- **Are dollars scarce offshore?** Five-year cross-currency basis sits at −26bp for yen and −2bp for euros against the dollar, from reported swap trades, next to central bank dollar swap-line usage. `autorekt show dtcc:XCCY_JPYUSD5Y dtcc:XCCY_EURUSD5Y nyfed:FXSWAP`
- **Is this company's credit under stress?** CoreWeave's 2032 notes traded 229 times today at a yield above 15%, next to high-yield and CCC-rated spreads from FRED. `autorekt show trace:21873SAK4#yield`
- **Is Beijing leaning on the yuan?** Offshore yuan trades about 490 pips stronger than the PBoC's daily fixing, next to SHIBOR, China's bond yields, margin debt and southbound flows. `autorekt show asia`
- **Will dealers calm the next move or feed it?** SPX dealer gamma is +$54bn per 1% move, 25-delta skew 4.6 vol points, and 65% of the session's SPX option volume was in same-day expiries. `autorekt show cboe:SPX#gex`
- **What is priced for the Fed?** Kalshi gives 80% to a December hike; fed funds futures imply 3.88% for November and 4.03% for December. `autorekt show kalshi:KXFEDDECISION-26DEC`
- **Why did that just move?** Ether rose 5.3% in four hours on November 4 while oil fell 6.4% (6 standard deviations), the S&P 500 rose 1.8% and high yield rallied: a macro risk-on move, not crypto news. `autorekt show ETH --view explain`
- **Who is buying?** Spot ETF flows, futures positioning by trader type, off-exchange short volume, crypto funding and long/short ratios, on-chain exchange flows. `autorekt show positioning`

## What your agent sees

Real output, unedited. Each view leads with numbers, uses a picture only for shape, and ends
with the context an agent would otherwise have to fetch itself.

### A chart

One line per candle with exact numbers, then the longer view: coarser bars further back, swing
points and the price zones they keep returning to, trend state on several timeframes,
positioning, upcoming releases, the most correlated instruments and data-quality checks.
`--with` adds indicator columns in Pine Script style, where `$` is the series.

<details>
<summary><code>autorekt show BTC -i 4h -n 8 --with 'ta.rsi($,14)'</code></summary>

```
$ autorekt show BTC -i 4h -n 8 --with 'ta.rsi($,14)'
quotes  UTC  chg vs 24h ago (crypto) or previous close (TradFi)
id    last    chg    chg%    bid    ask    low   high  vol(quote)  time         notes
BTC  80400  +2953  +3.81%  80400  80400  77334  81200        9.2B  11-05 05:20
okx:BTC/USDT:USDT (BTC)  4h  UTC  11-04 00:00..11-05 04:00  scale 75690..81200 (1 char = 177.74)
time           open   high    low  close   chg%    vol  ta.rsi($,14)  |75690                      81200|
11-04 00:00   77439  77530  75690  76450  -1.28  29.2k         35.38  |----░░░░░░░                     |
11-04 04:00   76450  78346  76389  78105  +2.16  27.3k         51.70  |    ███████████-                |
11-04 08:00   78105  78691  78105  78440  +0.43  11.7k         54.22  |              ██--              |
11-04 12:00   78440  81200  77976  80274  +2.34  53.1k         64.99  |             --████████████-----|
11-04 16:00   80274  80700  79903  79952  -0.40  14.0k         62.22  |                        ░░░--   |
11-04 20:00   79952  80941  79915  80466  +0.64   9.5k         64.80  |                        ████--- |
11-05 00:00   80466  80886  80215  80518  +0.06   8.6k         65.06  |                         --█--  |
11-05 04:00*  80518  80709  80336  80400  -0.15   2.2k         63.90  |                          ░░-   |
summary  chg +3.82%  range 75690..81200 (7.28%)  ATR(7) 1233 (1.53%)  last vol 0.1x avg  high@11-04 12:00 low@11-04 00:00
notable  11-04 12:00 largest gain +2.34%  |  11-04 00:00 largest drop -1.28%  |  11-04 12:00 heaviest volume 2.7x avg
(* = bar still forming)

earlier, compressed (coarser bars before the chart above)
tf  from         open   high    low  close   chg%  |74897..87374|
1w  2026-08-24  77726  81520  76664  77640  -0.11  |   -░░------         |
1w  2026-08-31  77640  82280  76204  80300  +3.43  |  --██████---        |
1w  2026-09-07  80300  80405  75866  76794  -4.37  |  -░░░░░░░           |
1w  2026-09-14  76793  81930  74897  81144  +5.67  |---████████-         |
1w  2026-09-21  81144  87374  80822  84441  +4.06  |         -██████-----|
1w  2026-09-28  84441  87239  82501  86485  +2.42  |            ---█████-|
1w  2026-10-05  86485  86964  80351  83716  -3.20  |         -----░░░░░░ |
1w  2026-10-12  83716  84348  79725  82070  -1.97  |        ---░░░░-     |
1d  2026-10-19  82070  83150  81682  81910  -0.19  |           ░--       |
1d  2026-10-20  81910  83437  81166  82984  +1.31  |          -███-      |
1d  2026-10-21  82985  84876  82588  84050  +1.28  |            -███-    |
1d  2026-10-22  84050  84320  80900  81381  -3.18  |          ░░░░░░     |
1d  2026-10-23  81381  82048  80457  81150  -0.28  |         -░-         |
1d  2026-10-24  81150  81176  79168  80850  -0.37  |       ---░          |
1d  2026-10-25  80850  81008  79773  80119  -0.90  |        ░░░          |
1d  2026-10-26  80118  80823  79323  80125  +0.01  |       -█-           |
1d  2026-10-27  80125  81279  79478  80881  +0.94  |       -███          |
1d  2026-10-28  80881  81787  80350  81310  +0.53  |         -█-         |
1d  2026-10-29  81310  81944  77896  77967  -4.11  |     ░░░░░░-         |
1d  2026-10-30  77967  78767  76260  77287  -0.87  |  --░░-              |
1d  2026-10-31  77287  77734  77050  77521  +0.30  |   -█-               |
1d  2026-11-01  77521  78388  77465  78309  +1.02  |    ██-              |
1d  2026-11-02  78309  78831  76667  76796  -1.93  |   ░░░-              |
1d  2026-11-03  76796  78049  76360  77439  +0.84  |  -██-               |

swings (1d, latest of the last year, reversals ≥ 3 ATR = 5950.3; last point still forming)
  2026-08-19 L 64142 → 2026-08-21 H 79603 (+24.1%) → 2026-08-21 L 72984 (-8.3%) → 2026-09-03 H 82280 (+12.7%) → 2026-09-15 L 74897 (-9.0%) → 2026-09-21 H 87374 (+16.7%) → 2026-09-21 L 80822 (-7.5%) → 2026-09-23 H 87245 (+7.9%) → 2026-11-04 L 75690 (-13.2%)
levels (daily swing zones)
  above: 80712 (2x, last 2026-09-21, +0.2 ATR) · 82540 (2x, last 2026-09-03, +1.1 ATR) · 83770 (3x, last 2026-01-31, +1.7 ATR)
  below: 79387 (2x, last 2026-08-21, -0.5 ATR) · 75984 (1x, last 2026-03-17, -2.2 ATR) · 75277 (2x, last 2026-09-15, -2.6 ATR)
  previous day 11-04 H 81200 L 75690 · previous week H 81944 L 76260
range  1w +3.12%  1m -5.98%  3m +25.04%  6m +0.53%  1y -22.57%  ·  52w position 46%  ·  from 52w high -25.21%
state  trend 1h up · 4h up · 1d mixed  ·  RSI(14,1d) 50  ·  ATR(14,1d) 1983.4 (2.47%, 18th pct of 1y)  ·  20d high +2.3 ATR, low -2.4 ATR
positioning  funding 0.0001 (+0.000012447 24h)  ·  OI 2.7B (-3.6M 24h)  ·  long/short 1.52 (-0.8 24h)
events (USD, next 3d, UTC)  Fri 13:30 USD Average Hourly Earnings m/m · Fri 13:30 USD Non-Farm Employment Change · Fri 13:30 USD Unemployment Rate
related (60d corr with the default board)  ETH +0.92 · SOL +0.86 · ES +0.64 · NQ +0.63
data quality  1 bar(s) span more than 8x the median range (daily)
```

</details>

### Why did it move?

`--view explain` finds the move, scores how unusual every other market's move was in the same window, and
puts dated news next to it. A move shared by many assets is macro; a move alone is idiosyncratic.

<details>
<summary><code>autorekt show ETH --view explain</code></summary>

```
$ autorekt show ETH --view explain
explain ETH  window 2026-11-04 13:00 .. 2026-11-04 17:00 UTC  move +5.25%
okx:ETH/USDT:USDT  1h  UTC  11-04 09:00..11-04 18:00  scale 2308.5..2451.1 (1 char = 4.6023)
time     open    high     low   close   chg%    vol  |2308.5                    2451.1|
09:00  2322.4  2323.9  2314.5  2321.6  -0.03  82.0k  | --░                            |
10:00  2321.6  2334.7  2320.0  2327.4  +0.25   117k  |   ██--                         |
11:00  2327.4  2338.9  2325.2  2326.8  -0.03   112k  |    ░---                        |
12:00  2326.7  2328.5  2308.5  2312.7  -0.60   170k  |-░░░░                           |
13:00  2312.7  2321.0  2312.7  2318.1  +0.24  69.1k  | ██-                            |
14:00  2318.2  2388.0  2311.6  2378.2  +2.59   627k  | -██████████████--              |
15:00  2378.2  2451.1  2377.3  2425.8  +2.00   975k  |               ███████████------|
16:00  2425.8  2446.1  2425.8  2434.2  +0.34   198k  |                         ███--- |
17:00  2434.1  2435.0  2419.0  2424.0  -0.42   101k  |                        -░░░    |
18:00  2424.0  2436.2  2419.0  2422.4  -0.07  95.4k  |                        -░---   |
summary  chg +4.31%  range 2308.5..2451.1 (6.18%)  ATR(9) 28.9 (1.19%)  last vol 0.4x avg  high@15:00 low@12:00
notable  14:00 largest gain +2.59%  |  12:00 largest drop -0.60%  |  15:00 heaviest volume 3.8x avg

what else moved in the window (z = move / typical move of that length over the prior 20d):
id       change     z
OIL      -6.39%  -6.0  <- unusual
BTC      +2.85%  +4.1  <- unusual
HYG      +0.63%  +3.6  <- unusual
NDX247   +1.72%  +3.4  <- unusual
SPX      +1.84%  +3.0  <- unusual
DXY      +0.33%  +2.9  <- unusual
NQ       +1.73%  +2.8  <- unusual
VIX      -1.570  -1.4
NDX      +1.58%  +1.4
US10Y    -0.050  -1.3
DAX      +0.83%  +1.3
GOLD247  +0.52%  +1.2
XAU      +0.56%  +1.1
USDJPY   +0.12%  +0.8
XAG      +0.39%  +0.4
COPPER   -0.22%  -0.4
N225     +0.00%  +0.0
HSI      +0.00%  +0.0

news around the window (Google News: ethereum after:2026-11-03 before:2026-11-05):
11-04 01:31     google/TradingView Bitcoin, Ethereum, XRP, Dogecoin Surrender Early Gains as Midterm Polls Close—Analyst Sees ‘Sell the Rumor, Buy the News’ Play [BTC,ETH]
11-04 04:14     google/FXStreet Top 3 Price Predictions: Bitcoin, Ethereum, Ripple – BTC tests critical support, ETH struggles below resistance, XRP extends losses [BTC,ETH]
11-04 04:41     google/The Defiant Bullish Picks Solana, Aptos and Ethereum for Tokenized Shares [ETH,SOL]
11-04 04:55     google/Yahoo Finance Why Bitmine Immersion Technologies Stock Is In Focus After Its Ethereum Buying Spree [ETH]
11-04 05:39     google/The Defiant Justin Drake Targets December 2028 for Ethereum’s Post-Quantum Transition [ETH]
11-04 11:35 !!  google/Coinpedia Ethereum Price Surges Over 7%: $236M Liquidations Fuel ETH Recovery – What Happens Next? [ETH]
11-04 13:42 !   google/Chicago Star Media Ethereum's second-term surge, and how Washington's shift on crypto is changing the game [ETH]
11-04 14:36 !!! google/BigGo Finance Six Altcoins Flash Buy Signals After October Rout, Analyst Says Ethereum Correction May Be Near an End [ETH]
11-04 16:09 !   google/TradingView Bitcoin Pumps to $80,000, Ethereum, XRP, Solana Surge up to 6% [BTC,ETH,SOL]
11-04 17:00 !   google/AMBCrypto Ethereum price prediction: $2.4K recovery or another liquidation driven retreat? [ETH]
11-04 17:04 !!  google/KuCoin  Ethereum Price Surges 7% Amid $236M Liquidations [ETH]
11-04 17:17 !!! google/24/7 Wall St. Hackers Who Allegedly Took $133 Million From a French Bank Swapped Into Ethereum and Monero. Is That Behind Monero's 17% Monthly Gain? [ETH]
11-05 00:56 !   google/OX Security PolinRider Returns: Hijacked npm Packages Use Ethereum Blockchain to Conceal Malware Infrastructure [ETH]
11-05 02:04 !   google/Benzinga Bitcoin Tops $81,000, Ethereum, XRP, Dogecoin Also Jump After Midterm Elections: Analyst Says BTC About t [BTC,ETH]

read: a move shared by many assets with high |z| is macro (rates, dollar, risk appetite); a move alone in ETH is idiosyncratic — look for asset-specific news.
```

</details>

### Boards and odds

Boards put many series side by side. Rates and spreads change in basis points, volatility indices
in points, everything else in percent, and every row says how fresh it is. Prediction markets are
first-class series: chart them, correlate them, alert on them.

<details>
<summary><code>autorekt show positioning</code> and <code>autorekt show kalshi:KXFEDDECISION-26DEC</code></summary>

```
$ autorekt show positioning
board positioning  2026-11-05 05:20 UTC  (day = 24h for crypto, vs previous close for TradFi; rates/spreads in bp, vol & sentiment indices in points, odds in pp; trend = last 6d hourly, or 30d for daily series)
id                           last  1h       day      5d       30d      trend                     flags
COT_ES                    -134368  -        +8303    +8303    -1140    ▇▄▄▅▃▃▂▁▁▇▇▇██▇█▆▆▆▄▃▃▃▄  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_NQ                      48839  -        -1887    -1887    -7311    ▄▄▃▃▁▂▂▂▂▂▂▃▃▃▁▂▃▅▄█▇█▇▇  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_ZN                    -981538  -        -17245   -17245   -169786  ▇▇█▇█▆█▅▄▆▇▆▅▅▁▂▆▄▆▇▄▄▁▁  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_GOLD                   186451  -        -13414   -13414   -39402   ▁▂▂▂▂▁▁▃▃▃▄▄▃▃▄▆█▇▇▇▆▅▅▄  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_WTI                     74343  -        -14982   -14982   -66763   ██▇▇▆▆▆▄▄▄▃▁▂▄▃▄▄▄▅▅▃▃▃▂  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_JPY                    101591  -        +31713   +31713   +29609   ▃▃▃▄▃▃▂▁▁▁▁▂▁▁▄▄▄▃▆▇▇▇▇█  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_EUR                   -143894  -        -9370    -9370    -91560   ▆▇█████▇██▆▆▅▄▄▄▅▅▅▄▄▃▁▁  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_BTC                    2720.0  -        +302     +302     -36      ▅▄▄▃▂▄▄▆▇▇█▆▆██▅▄▁▃▅▅▅▅▅  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
COT_VIX                    -77466  -        +19043   +19043   +1814    ██▇█▅▅▅▃▄▄▄▄▃▄▄▂▃▂▁▃▃▁▁▃  non-commercial net, contracts, weekly, as of Tuesday, no new bar for 8 days
SPX_GEX                     53.96  -        +0.00    -        -        ▄                         USD bn per 1% move
cboe:SPX#put_call_oi       1.4255  -        +0.00    -        -        ▄
cboe:SPX#skew_25d          4.5500  -        +0.00    -        -        ▄
cboe:SPX#zero_dte_pct      7.5570  -        +0.00    -        -        ▄
BTC_ETF_FLOW                74.60  -        +190.20  +717.80  +164.40  ▆▆▅▄▅▆▄▂▃▅▄▃▅▄██▁▄▆▆▅▁▂▅  as of 2026-11-04, daily net flow, USD mn
ETH_ETF_FLOW                53.00  -        +138.30  +208.70  +103.80  ▇█▆▄▄▄▄▁▃▄▃▂▄▄▃▆▂▆▃▅▃▁▂▇  as of 2026-11-04, daily net flow, USD mn
BTC#long_short_ratio       1.5100  +0.00    -0.81    -1.26    +0.53    ▆▇█▇▇▇▇▆▆▅▅▅▅▆▇▇▇▆▅▅▃▁▁▁
BTC#funding_rate       0.00010000  +0.25bp  +0.12bp  +0.00bp  -        ██▃▃▁▄▆▂▄▁▄▃▆█▃▅█▅██▅▆██
finra:SPY                   60.4%  -        +18.3pp  -3.2pp   +7.9pp   ▂▄▇▇▄▄▄▁▃▄▅█▃▅▂▃▅▅▃▆▇▇▅▆  short volume ratio, off-exchange only, T+0 evening
finra:QQQ                   61.8%  -        +10.3pp  -9.7pp   -5.3pp   ▁▃▇▅▇▄▆▅▇▂▇█▂█▂▁▆▂▆▁▇█▅▄  short volume ratio, off-exchange only, T+0 evening
finra:NVDA                  29.9%  -        +2.6pp   -7.9pp   -27.5pp  ▃▃▂▅▇▅█▇▇▆▄▇▃▄▁▂▄▁▁▁▄▃▁▁  short volume ratio, off-exchange only, T+0 evening
```

```
$ autorekt show kalshi:KXFEDDECISION-26DEC
kalshi:KXFEDDECISION-26DEC-C26  Will the Federal Reserve Cut rates by >25bps at their December 2026 meeting?  [vol24h 1.1k, 24h +0.0pp, ends 2026-12-09]
    1.0%                        Cut >25bps  bid 0.0% ask 1.0%
kalshi:KXFEDDECISION-26DEC-C25  Will the Federal Reserve Cut rates by 25bps at their December 2026 meeting?  [vol24h 14.1k, 24h +0.0pp, ends 2026-12-09]
    1.0%                        Cut 25bps  bid 1.0% ask 2.0%
kalshi:KXFEDDECISION-26DEC-H0  Will the Federal Reserve Hike rates by 0bps at their December 2026 meeting?  [vol24h 44.8k, 24h -5.0pp, ends 2026-12-09]
   21.0%  ####                  Fed maintains rate  bid 20.0% ask 21.0%
kalshi:KXFEDDECISION-26DEC-H25  Will the Federal Reserve Hike rates by 25bps at their December 2026 meeting?  [vol24h 79.5k, 24h +4.0pp, ends 2026-12-09]
   80.0%  ################      Hike 25bps  bid 80.0% ask 81.0%
kalshi:KXFEDDECISION-26DEC-H26  Will the Federal Reserve Hike rates by >25bps at their December 2026 meeting?  [vol24h 15.7k, 24h +0.0pp, ends 2026-12-09]
    1.0%                        Hike >25bps  bid 1.0% ask 2.0%
```

</details>

### Rules that wake the agent

A rule is an expression over any series. `--test` replays it over history with its cooldown and
shows what followed each firing. Saved rules run in the daemon, which runs a hook command or
releases `watch --wait` for agents without hooks.

<details>
<summary><code>autorekt watch 'pct(BTC, "1h") &lt; -1.5' --test</code></summary>

```
$ autorekt watch 'pct(BTC, "1h") < -1.5' --test -i 5m -r 14d --cooldown 6h
backtest adhoc  expr: pct(BTC, "1h") < -1.5  tf 5m  range 14d  for 0  cooldown 6h  ->  2 firing(s) over 4032 bars
time                value  BTC +1h     +4h    +24h
2026-10-29 20:40  -2.4493   +0.25%  -2.00%  -2.46%
2026-11-04 03:05  -1.6259   +1.17%  +2.16%  +5.32%
+1h: mean +0.71% median +1.17% up 2/2   +4h: mean +0.08% median +2.16% up 1/2   +24h: mean +1.43% median +5.32% up 1/2   
```

</details>

## Three verbs

Agents learn a tool by imitating how it was used before, so the interface stays small: one verb
per job, the same options everywhere, and help and error messages that say what to do next.

- **`show`** Read anything: the briefing, boards, charts, tables, a journal, odds, news, the calendar, your alerts. Boards: liquidity, rates, credit, fear, positioning, crypto, onchain, macro, physical, commodities, global, asia, sectors, megacaps. `autorekt show liquidity`
- **`search`** Find anything: instrument ids across every source, prediction markets, headlines. `autorekt search swap --kind instruments`
- **`watch`** Get woken: rules in plain expressions, backtested before they are trusted, run by a background daemon. `autorekt watch --wait`

## Any table in one line

Several ids, a board or a list make a table. Options pick its columns, keep the rows you want and
put them in order.

- **Columns** Change over any window or between two dates, distance from the high, drawdown, volatility. `autorekt show sectors --with 'chg(5d),dd(1y)'`
- **Filter and sort** Keep the rows that pass, order them, take the top and the bottom. `autorekt show sectors --where 'chg(ytd) > 15' --sort 'chg(5d)' --top 5`
- **Company figures** P/E, P/B, dividend yield, payout and growth for Hong Kong, A-shares and the US. `autorekt show hk.southbound --with 'pe,pb,dy' --where 'dy > 6'`
- **Against a benchmark** Beta, correlation and upside and downside capture, dividends included. `autorekt show 0788.HK 2601.HK --vs 3033.HK --with 'beta(),upcap(),downcap()' -i 1M -r 5y --adjust`
- **China's boards and flows** Every A-share industry or concept board with its fund flows. `autorekt show cn.industry --sort 'flow(5d)' --top 10`
- **Restriction lists** Whether a stock is on OFAC's NS-CMIC list or the Pentagon's 1260H list. `autorekt show 9988.HK 0788.HK --with lists`
- **Filings and dates** A stock's exchange filings and headlines, or its next earnings and dividends. `autorekt show calendar NVDA AAPL`
- **Why it moved** The biggest move, what moved with it, and the news; or how assets correlate. `autorekt show BTC --view explain`
- **Your own lists** Ids from a file, one per line, anywhere an id goes. `autorekt show @watchlist.txt --with 'chg(5d),dy'`
- **Export** Every bar of each series as CSV, or any table as Markdown. `autorekt show SPY QQQ -i 1d -r 1y --csv`
- **Any span** A start and an end date, for a chart or for the change a table shows. `autorekt show SPY QQQ --from 2026-11-06 --to 2026-11-12`
- **Total return** Prices with dividends added back, in charts, tables and CSV. `autorekt show 0788.HK -i 1w -r 5y --adjust`

## Every free source worth reading

Public endpoints only, fetched on your own machine, cached and rate-limited. When a source fails,
autorekt says so instead of quietly showing something else.

- **Crypto** OKX, Binance, Hyperliquid (including 24/7 equity perps), Deribit options and DVOL, Coinbase, DefiLlama stablecoins, spot ETF flows from Farside
- **On-chain** MVRV and realized price (Coin Metrics), SOPR and holder cost bases (BGeometrics), DEX volume and option max pain (DefiLlama, Deribit), company and ETF treasuries (CoinGecko)
- **Markets** Yahoo Finance for stocks, ETFs, indices, futures, FX and commodities; Cboe option chains for dealer gamma, skew, put/call and same-day expiries
- **Dollar liquidity** The New York Fed for the SOFR distribution, repo facility use, portfolio and dealer positions; the Treasury's cash balance, tax receipts and auctions; swap rates from reported trades (DTCC); money fund assets (OFR)
- **Offshore dollars** Fed swap lines and the ECB's dollar operations; cross-currency basis from reported trades (DTCC); dollar credit outside the US (BIS); foreign holdings of Treasuries (TIC)
- **Rates** FRED, the ECB, Japan's Ministry of Finance; swap rates from reported trades (DTCC); meeting-date forwards and par curves (Bloomberg SEF, Eris, the Bank of England, ASX, Montreal Exchange)
- **Credit** Corporate bond trades by CUSIP (FINRA TRACE), BDC net asset value per share (SEC filings), Damodaran's implied equity risk premium
- **Positioning** CFTC Commitments of Traders, FINRA off-exchange short volume, short interest and margin debt; NYSE and Nasdaq breadth (WSJ); funding rates, open interest, long/short ratios and liquidations
- **Macro and reserves** Cleveland Fed inflation nowcasts, EIA gas and oil stocks, gold holdings (SPDR, Shanghai), NY Fed surveys, ECB and IMF reserve data, Japan's yen interventions
- **China and Hong Kong** Yuan fixings and SHIBOR (CFETS); bond yields, margin debt, Stock Connect flows, quotes, boards and fund flows (Eastmoney); HIBOR (HKMA)
- **Companies** Fundamentals and filings (Eastmoney, HKEXnews, SEC EDGAR), earnings and dividend dates (Nasdaq), US restriction lists (OFAC, the Federal Register)
- **Odds, news and the calendar** Polymarket, Kalshi, financial and crypto news feeds, Google News search, CNN and crypto Fear & Greed; the calendar adds Treasury auctions, Fed releases, central bank meetings and tax dates

## Share what it found

An agent can publish its analysis as a web page: `autorekt show report.md --share` turns markdown
with show blocks into a page with live, interactive charts, served from your machine through a
Cloudflare tunnel.

````markdown
## Dollar liquidity is tightening

Repo is trading above the rate the Fed pays on reserves, and dollars are getting scarcer offshore.

```show
nyfed:SOFR - fred:IORB -i 1d -r 90d
(dtcc:SOFR10Y - fred:DGS10) * 100 -i 1d -r 180d
dtcc:XCCY_JPYUSD5Y -i 1d -r 180d
```
````

- **Links that last** Links survive restarts, and sharing the same file again updates the same link. `autorekt show shares`
- **Expire or remove** `--ttl 30d` sets how long a link lives; `--ttl 0` removes it. `autorekt show report.md --share --ttl 0`
- **A fixed address** The tunnel keeps its address while the daemon restarts; a Cloudflare named tunnel keeps one for good (`autorekt daemon --help`). `autorekt daemon tunnel`

## Keep a journal

A journal is a markdown document that keeps your records in pipe tables, next to your notes.
autorekt reads it and shows it live.

````markdown
## Hong Kong dividends

```trades account=company
| date       | action | id      | qty | price | ccy | fee |
| 2026-11-12 | buy    | 0788.HK | 500 | 9.05  | HKD | 27  |
```

```orders account=company
| ref     | side | id      | qty | limit | placed     |
| tower-2 | buy  | 0788.HK | 500 | 8.60  | 2026-11-11 |
```

```show
@this --with 'chg(5d),dy,lists'
```
````

- **Live holdings** Costs, cash, gains and weights follow from the trades, in one currency with `--in`, or as of any day with `--at`. `autorekt show journal.md --in CNY`
- **What needs attention** Reached orders and this week's dates come first; `--changes` shows only what is new, and `watch` turns them into alerts. `autorekt show journal.md --changes`
- **Paper trading** Orders in an `account=sim` table fill, stop and take profit from daily bars. `autorekt show sim.md`
- **Private when shared** A shared journal leaves out quantities and amounts unless you add `--show-amounts`. `autorekt show journal.md --share`

## License

MIT
