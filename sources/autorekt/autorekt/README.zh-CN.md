# autorekt

[English](README.md) | 简体中文

**让你的 AI 成为华尔街分析师。**

数据中心里已经坐满了天才。在金融市场上，限制它们的是能看到什么。autorekt 把整盘行情交给你的 agent：所有资产类别的价格、美元流动性和离岸美元资金、细到单只债券的信用、互换利差、市场仓位、期权伽马、链上数据、中国的资金面、预测市场赔率、新闻和宏观日历，全部变成它读得懂的紧凑文本。你和你的 agent 可以随时看清全球资本的流向，并在出事时第一时间被叫醒。

<details>
<summary>agent 形成判断之前读的简报（<code>autorekt show</code>，完整输出）</summary>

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

> *autorekt*（名词）：自动爆仓器。它把世上所有的 K 线、资金费率、信用利差和预测市场都交给你的 agent，让它能以前所未有的自信犯错。以前的人只能手动爆仓。本项目不构成投资建议；如果构成，它会起一个更让人放心的名字。

## 安装

把这段提示词交给你的 agent：

```text
安装 autorekt（https://autorekt.com，源码在 https://github.com/autorekt/autorekt）。
1. 先装预编译的二进制：Linux 或 macOS 上运行 `curl -fsSL https://autorekt.com/install.sh | sh`； Windows 上在 PowerShell 里运行 `irm https://autorekt.com/install.ps1 | iex`，或在 CMD 里运行`curl -fsSL https://autorekt.com/install.cmd -o install.cmd && install.cmd && del install.cmd`。
2. 如果失败，就从源码编译：克隆仓库，运行 `cargo build --release`，把生成的二进制放到 PATH 上。这台机器上已有的 Rust 工具链够新就直接用它。缺少或版本太旧的 Rust 工具链、C 编译器和其他编译依赖，按人在这个系统上的正常做法安装：官方安装程序或系统的包管理器（例如 https://rustup.rs的 rustup、build-essential、Xcode 命令行工具、Visual Studio Build Tools）。
3. 遇到任何问题都自己排查，直到一切正常；必要时可以修改代码，并告诉我改了什么。
4. 运行 `autorekt show` 确认能用，然后从 `autorekt --help` 学习命令。
```

- **数据不离开你的机器** 不需要账号、API 密钥，没有遥测。数据直接取自公开数据源，只有分享网页时才会开 Cloudflare 隧道。
- **容易核实** autorekt 访问的每个网络地址都明文写在源码里。
- **想先审计也可以** 用下面这段提示词，agent 会读完整个仓库、报告所有风险后再编译安装。会慢一些，也会消耗大量 token。

```text
安装 autorekt 之前先审计它。克隆 https://github.com/autorekt/autorekt，读完整个仓库：Rust 源码、编译脚本、Cargo.toml 和 Cargo.lock 里的依赖、site/install/ 里的安装脚本，以及 GitHub 工作流。找出所有有风险的地方：它访问哪些网络地址、发送了什么；它在自己的目录（~/.autorekt）之外读写哪些文件；它会运行哪些命令（钩子、监控脚本、下载的 cloudflared）；本地 HTTP 服务暴露了什么；公网隧道；以及不常见或无人维护的依赖。特别核实“它从不连接作者运营的服务器”这一说法。把每个风险连同文件和行号、严重程度、能否关闭一起告诉我，然后等我同意。同意后用审计过的源码运行 `cargo build --release` 编译（需要时按正常方式安装 Rust 工具链），把二进制放到 PATH 上，再运行 `autorekt show` 确认能用。
```

支持技能（skill）的 agent，比如 Claude Code，还可以加载 [skills/autorekt/SKILL.md](https://github.com/autorekt/autorekt/blob/main/skills/autorekt/SKILL.md)，它会告诉 agent 什么时候、怎样使用 autorekt。autorekt 只观察，从不交易。

## 瓶颈在数据，不在智力

问一个模型"市场为什么动了"，它只能翻出过时的训练数据和几条新闻标题。好的分析师不会靠猜：形成判断之前，他们会先看利率和资金面、资金流向和仓位、期权和赔率，以及同一时间还有什么在动。这些数据分散在几十个来源里，格式、单位和发布时滞各不相同，大部分从来不上新闻。

autorekt 把它们汇集成一个为模型设计的统一视图：数字优先，每个数字都标明新鲜程度，并附上分析师本来就要自己算的统计量。下面这些问题，你的 agent 现在可以用数据而不是猜测来回答（数据来自 2026 年 11 月初到 12 月初）：

- **美元流动性在收紧吗？** 隔夜回购利率比美联储付给准备金的利率高 7 个基点，其 99 分位高 15 个基点；10 年期互换利差为 −42 个基点；旁边还有财政部现金余额、常备回购便利的用量和一级交易商的持仓。`autorekt show liquidity`
- **离岸美元紧张吗？** 来自申报互换成交，5 年期货币互换基差日元那条在 −26 个基点、欧元那条在 −2 个基点，旁边是央行美元互换额度的用量。`autorekt show dtcc:XCCY_JPYUSD5Y dtcc:XCCY_EURUSD5Y nyfed:FXSWAP`
- **这家公司的信用是不是出问题了？** CoreWeave 的 2032 年到期债券当天成交 229 笔、收益率超过 15%，旁边是 FRED 的高收益和 CCC 评级利差。`autorekt show trace:21873SAK4#yield`
- **北京在托人民币吗？** 离岸人民币比人民银行每天公布的中间价强约 490 个点，旁边是 SHIBOR、中国国债收益率、两融余额和南向资金。`autorekt show asia`
- **交易商会平抑下一次波动，还是放大它？** 标普 500 的交易商伽马为每 1% 波动 +540 亿美元，25 delta 偏度为 4.6 个波动率点，当天标普期权成交量的 65% 来自当日到期的合约。`autorekt show cboe:SPX#gex`
- **市场给美联储定价了什么？** Kalshi 给 12 月加息 80% 的概率；联邦基金期货隐含 11 月 3.88%、12 月 4.03%。`autorekt show kalshi:KXFEDDECISION-26DEC`
- **刚才为什么会动？** 11 月 4 日以太坊在四小时内上涨 5.3%，同一时间原油下跌 6.4%（6 个标准差），标普 500 上涨 1.8%，高收益债走强：这是宏观的风险偏好回升，不是加密圈的新闻。`autorekt show ETH --view explain`
- **谁在买？** 现货 ETF 资金流、按交易者类型划分的期货仓位、场外卖空成交、加密资金费率和多空比、链上交易所流入流出。`autorekt show positioning`

## 你的 agent 看到什么

以下都是未经修改的真实输出。每个视图都以数字开头，图形只用来表现形态，最后附上 agent 本来需要自己去查的背景信息。

### K 线图

每根 K 线一行，给出精确数字；然后是更长周期的视角：更早的粗粒度 K 线、波段高低点和价格反复回到的区域、多个周期上的趋势状态、仓位、即将公布的数据、相关性最高的品种，以及数据质量检查。`--with` 用 Pine Script 风格的写法加上指标列，其中 `$` 代表这条序列。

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

### 为什么会动？

`--view explain` 找到这次波动，衡量同一时间窗口里其他每个市场的波动有多不寻常，并把带时间的新闻放在旁边。
很多资产一起动，是宏观因素；只有它自己在动，是个别因素。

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

### 看板和赔率

看板把很多序列并排放在一起。利率和利差的变化以基点计，波动率指数以点计，其他以百分比计，每一行都标明数据的新鲜程度。预测市场是一等公民：可以画图、算相关性、设提醒。

<details>
<summary><code>autorekt show positioning</code> 和 <code>autorekt show kalshi:KXFEDDECISION-26DEC</code></summary>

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

### 唤醒 agent 的规则

规则是基于任何序列的表达式。`--test` 会带着冷却时间在历史数据上回放这条规则，并显示每次触发之后发生了什么。保存的规则由守护进程运行：触发时执行钩子命令，或者让没有钩子的 agent 从
`watch --wait` 中返回。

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

## 三个动词

agent 学用一个工具，靠的是模仿它以前被怎么用。所以接口尽量小：一件事一个动词，所有命令的选项含义一致，帮助和错误信息会告诉你下一步该做什么。

- **`show`** 查看一切：简报、看板、K 线、表格、journal、赔率、新闻、日历、你的提醒。看板：liquidity、rates、credit、fear、positioning、crypto、onchain、macro、physical、commodities、global、asia、sectors、megacaps。`autorekt show liquidity`
- **`search`** 查找一切：所有来源的品种代码、预测市场、新闻标题。`autorekt search swap --kind instruments`
- **`watch`** 被叫醒：用普通表达式写规则，先回测再信任，由后台守护进程运行。`autorekt watch --wait`

## 一行命令出表格

多个代码、一个看板或一个列表就是一张表格。选项决定它有哪些列、保留哪些行、按什么排序。

- **任选列** 任意窗口或两个日期之间的涨跌、距高点、最大回撤、波动率。`autorekt show sectors --with 'chg(5d),dd(1y)'`
- **筛选和排序** 只保留满足条件的行，排序，取头尾。`autorekt show sectors --where 'chg(ytd) > 15' --sort 'chg(5d)' --top 5`
- **公司基本面** 港股、A 股和美股的市盈率、市净率、股息率、派息比例和增长。`autorekt show hk.southbound --with 'pe,pb,dy' --where 'dy > 6'`
- **对比基准** 贝塔、相关性、上行和下行捕获，可含股息。`autorekt show 0788.HK 2601.HK --vs 3033.HK --with 'beta(),upcap(),downcap()' -i 1M -r 5y --adjust`
- **A 股板块和资金** 每个行业或概念板块及其资金流向。`autorekt show cn.industry --sort 'flow(5d)' --top 10`
- **限制名单** 股票是否在 OFAC 的 NS-CMIC 名单或美国国防部的 1260H 名单上。`autorekt show 9988.HK 0788.HK --with lists`
- **公告和日期** 一只股票的交易所公告和新闻，或下一次财报和派息日期。`autorekt show calendar NVDA AAPL`
- **为什么会动** 找到最大的一次波动、同时在动的市场和新闻；或者资产之间的相关性。`autorekt show BTC --view explain`
- **你自己的列表** 从文件读取代码，每行一个，任何能写代码的地方都能用。`autorekt show @watchlist.txt --with 'chg(5d),dy'`
- **导出** 每个序列的每根 K 线导出为 CSV，任何表格导出为 Markdown。`autorekt show SPY QQQ -i 1d -r 1y --csv`
- **任意区间** 指定开始和结束日期，用于图表或表格里的涨跌。`autorekt show SPY QQQ --from 2026-11-06 --to 2026-11-12`
- **总回报** 加回股息的价格，用于图表、表格和 CSV。`autorekt show 0788.HK -i 1w -r 5y --adjust`

## 所有值得读的免费数据源

只用公开接口，在你自己的机器上获取，带缓存和限速。某个来源出错时，autorekt 会直接说出来，而不是悄悄换成别的数据。

- **加密货币** OKX、Binance、Hyperliquid（包括 7×24 小时交易的美股永续合约）、Deribit 期权和 DVOL、Coinbase、DefiLlama 稳定币、Farside 的现货 ETF 资金流
- **链上数据** MVRV 和已实现价格（Coin Metrics）、SOPR 和持有者成本（BGeometrics）、DEX 成交量和期权最大痛点（DefiLlama、Deribit）、上市公司和 ETF 持币（CoinGecko）
- **市场行情** Yahoo Finance 的股票、ETF、指数、期货、外汇和大宗商品；Cboe 期权链，用于交易商伽马、偏度、看跌看涨比和当日到期期权
- **美元流动性** 纽约联储的 SOFR 分布、回购便利用量、持仓组合和交易商持仓；美国财政部的现金余额、税收入库和国债拍卖；来自申报交易的互换利率（DTCC）；货币基金资产（OFR）
- **离岸美元** 美联储互换额度和欧洲央行的美元操作；来自申报交易的货币互换基差（DTCC）；美国以外的美元信贷（BIS）；外国持有的美国国债（TIC）
- **利率** FRED、欧洲央行、日本财务省；来自申报交易的互换利率（DTCC）；议息日远期和平价曲线（Bloomberg SEF、Eris、英格兰银行、ASX、蒙特利尔交易所）
- **信用** FINRA TRACE 按 CUSIP 的公司债成交，SEC 申报中的 BDC 每股净值，Damodaran 隐含股权风险溢价
- **市场仓位** CFTC 持仓报告、FINRA 场外卖空成交、卖空余额和保证金债务；纽交所和纳斯达克涨跌家数（WSJ）；资金费率、未平仓合约、多空比和爆仓
- **宏观和储备** 克利夫兰联储通胀即时预测、EIA 天然气和原油库存、黄金持仓（SPDR、上海）、纽约联储各项调查、欧洲央行和 IMF 储备数据、日本汇率干预
- **中国和香港** 人民币中间价和 SHIBOR（中国外汇交易中心）；国债收益率、两融余额、沪深港通资金、行情、板块和资金流向（东方财富）；港元拆息（香港金管局）
- **公司** 基本面和公告（东方财富、港交所披露易、SEC EDGAR），财报和派息日期（纳斯达克），美国限制名单（OFAC、联邦公报）
- **赔率、新闻和日历** Polymarket、Kalshi、财经和加密新闻源、Google 新闻搜索、CNN 和加密恐惧贪婪指数；日历还加上国债拍卖、美联储数据发布、各国央行会议和缴税日

## 分享分析结果

agent 可以把分析发布成网页：`autorekt show report.md --share` 会把带show 块的 markdown 变成一个带实时交互图表的页面，通过 Cloudflare 隧道从你的机器上提供访问。

````markdown
## Dollar liquidity is tightening

Repo is trading above the rate the Fed pays on reserves, and dollars are getting scarcer offshore.

```show
nyfed:SOFR - fred:IORB -i 1d -r 90d
(dtcc:SOFR10Y - fred:DGS10) * 100 -i 1d -r 180d
dtcc:XCCY_JPYUSD5Y -i 1d -r 180d
```
````

- **链接长期有效** 重启后链接仍然有效，再次分享同一个文件会更新同一个链接。`autorekt show shares`
- **到期或删除** `--ttl 30d` 设定有效期，`--ttl 0` 删除链接。`autorekt show report.md --share --ttl 0`
- **固定地址** 守护进程重启时隧道地址不变；用 Cloudflare 命名隧道可以永久固定地址（见 `autorekt daemon --help`）。`autorekt daemon tunnel`

## 记一本交易日志

journal 是一份 markdown 文档，在你的笔记旁边用竖线表格记录交易。autorekt 读取它并实时显示。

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

- **实时持仓** 成本、现金、盈亏和占比由交易记录推出；`--in` 换算成一种货币，`--at` 回看任意一天。`autorekt show journal.md --in CNY`
- **需要处理的事** 已到达的挂单和本周的日期排在最前面；`--changes` 只显示新出现的，`watch` 把它们变成提醒。`autorekt show journal.md --changes`
- **模拟交易** `account=sim` 表格里的挂单按每日 K 线自动成交、止损和止盈。`autorekt show sim.md`
- **分享时保护隐私** 分享的 journal 默认不显示数量和金额，加 `--show-amounts` 才显示。`autorekt show journal.md --share`

## 许可证

MIT
