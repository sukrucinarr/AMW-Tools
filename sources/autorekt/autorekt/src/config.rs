//! Runtime configuration: `$AUTOREKT_HOME` (default `~/.autorekt`) holds config.yaml,
//! aliases.yaml, rules/, monitors/, the SQLite store and the daemon socket.

use chrono::Datelike;
use serde::Deserialize;
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::OnceLock;

#[derive(Debug, Default, Deserialize, Clone)]
pub struct Config {
    /// Exchange used when an alias like `BTC` names a crypto asset. Default: okx.
    pub default_exchange: Option<String>,
    /// Per-provider base URL overrides, e.g. `binance_futures: https://fapi.binance.com`.
    #[serde(default)]
    pub base_urls: BTreeMap<String, String>,
    /// Optional HTTP(S) proxy for all requests.
    pub proxy: Option<String>,
    /// Boards for `autorekt show NAME`.
    #[serde(default)]
    pub boards: BTreeMap<String, Vec<String>>,
    /// Port of the chart server (0 = pick a free one).
    pub share_port: Option<u16>,
    /// Public base URL for shared charts: your own tunnel or reverse proxy, or the named tunnel's address.
    pub share_base_url: Option<String>,
    /// File holding a Cloudflare named-tunnel token: the daemon runs that tunnel, which serves
    /// share_base_url and points at share_port.
    pub share_tunnel_token_file: Option<String>,
    /// Disable starting a cloudflared quick tunnel for `share`.
    #[serde(default)]
    pub share_no_tunnel: bool,
    /// Create a shared chart for each rule firing and pass it to hooks as AUTOREKT_CHART_URL.
    #[serde(default)]
    pub hook_chart_url: bool,
    /// Contact details sent to the SEC with each request for US fundamentals (it requires them).
    pub sec_contact: Option<String>,
    /// Hook run for monitor alerts that do not name their own hook.
    pub default_hook: Option<String>,
    /// Series the daemon samples periodically (for metrics with no public history).
    /// Defaults to a small set (Hyperliquid OI, Deribit put/call and skew) when absent.
    pub record: Option<Vec<RecordSpec>>,
    /// Prediction markets shown by `brief` (ids; Kalshi series prefixed `series:` pick the next event).
    pub brief_odds: Option<Vec<String>>,
    /// OKX swap families whose liquidations the daemon collects (default BTC, ETH, SOL).
    pub liquidations: Option<Vec<String>>,
}

#[derive(Debug, Deserialize, Clone)]
pub struct RecordSpec {
    pub id: String,
    #[serde(default = "five_min")]
    pub every: String,
}

fn five_min() -> String {
    "5m".into()
}

pub fn home() -> PathBuf {
    if let Ok(h) = std::env::var("AUTOREKT_HOME") {
        return PathBuf::from(h);
    }
    std::env::home_dir().expect("no home directory found; set AUTOREKT_HOME").join(".autorekt")
}

pub fn get() -> &'static Config {
    static CFG: OnceLock<Config> = OnceLock::new();
    CFG.get_or_init(|| {
        let path = home().join("config.yaml");
        match std::fs::read_to_string(&path) {
            Ok(t) => serde_yaml::from_str(&t).unwrap_or_else(|e| {
                eprintln!("error: invalid {}: {e}", path.display());
                std::process::exit(2)
            }),
            Err(_) => Config::default(),
        }
    })
}

pub fn default_exchange() -> String {
    std::env::var("AUTOREKT_EXCHANGE").ok().or_else(|| get().default_exchange.clone()).unwrap_or_else(|| "okx".into())
}

pub fn base_url(key: &str, default: &str) -> String {
    get().base_urls.get(key).cloned().unwrap_or_else(|| default.to_string())
}

pub fn default_board() -> Vec<String> {
    if let Some(b) = get().boards.get("default") {
        return b.clone();
    }
    [
        "BTC", "ETH", "SOL", "HYPE", "SPX", "NDX", "ES", "NQ", "VIX", "MOVE", "US10Y", "DXY", "USDJPY", "GOLD", "SILVER",
        "COPPER", "WTI", "HYG", "NIKKEI", "HSI", "DAX", "FNG", "CNNFNG", "DVOL",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect()
}

pub fn board(name: &str) -> Option<Vec<String>> {
    if name == "default" {
        return Some(default_board());
    }
    if let Some(b) = get().boards.get(name) {
        return Some(b.clone());
    }
    let preset: &[&str] = match name {
        "crypto" => &[
            "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE", "SUI", "FNG", "DVOL", "STABLES", "CB_PREMIUM_BP|(coinbase:BTC/USD / okx:BTC/USDT - 1) * 10000", "BTC_ETF_FLOW", "ETH_ETF_FLOW",
            "IBIT", "MSTR", "COIN", BTC_VS_REALIZED, "coinmetrics:BTC#mvrv", "coinmetrics:BTC#exchange_netflow", "bgeo:BTC#nupl", "bgeo:BTC#sopr", "deribit:BTC#max_pain", "llama:PERP_OI",
            "llama:DEX_VOLUME", "coingecko:BTC_TREASURY_TOTAL",
        ],
        "onchain" => &[
            BTC_VS_REALIZED, "ETH_VS_REALIZED_PCT|(ETH / coinmetrics:ETH#realized_price - 1) * 100", "coinmetrics:BTC#mvrv", "coinmetrics:BTC#realized_price", "bgeo:BTC#sth_realized_price",
            "bgeo:BTC#lth_realized_price", "bgeo:BTC#nupl", "bgeo:BTC#sopr", "bgeo:BTC#mvrv_zscore", "coinmetrics:BTC#exchange_netflow", "coinmetrics:BTC#exchange_reserve",
            "coinmetrics:ETH#mvrv", "coinmetrics:ETH#exchange_netflow", "llama:CEX_BALANCE#binance", "llama:CEX_BTC#binance", "coingecko:BTC_TREASURY_TOTAL", "mempool:HASHRATE",
            "mempool:DIFFICULTY_ADJUSTMENT", "llama:DEX_VOLUME", "llama:PERP_OI", "STABLES", "deribit:BTC#max_pain", "deribit:BTC#option_oi", "COT_BTC", "COT_ETH",
        ],
        "macro" => &[
            "SPX", "NDX", "RUT", "VIX", "MOVE", "US3M", "US10Y", "US30Y", "DXY", "USDJPY", "EURUSD", "GOLD", "WTI", "COPPER", "HYG", "TLT", "GDPNOW", "CPI_NOWCAST", "CORE_CPI_NOWCAST",
            "cleveland:CORE_PCE_NOWCAST", "nyfedres:MCT", "nyfedres:SCE_INFL_1Y", "ecbspf:HICP_LT", "GSCPI", "imf:COFER_USD_SHARE",
        ],
        "global" => &["SPX", "STOXX50", "DAX", "FTSE", "NIKKEI", "TOPIX", "HSI", "CSI300", "KOSPI", "NIFTY", "ASX", "USDJPY", "USDCNH", "EURUSD", "US10Y", "EA10Y", "JGB10Y", "CGB10Y"],
        "fear" => &[
            "VIX1D", "VIX9D", "VIX", "VIX3M", "VVIX", "MOVE", "SKEW", "OVX", "GVZ", "DVOL", "ETHDVOL", "FNG", "CNNFNG", "SPX_GEX", "cboe:SPX#skew_25d", "COR1M", "COR3M", "DSPX", EQUAL_WEIGHT,
            NYSE_AD, "NYSE_HL|wsj:NYSE_NEW_HIGHS - wsj:NYSE_NEW_LOWS", "ERP", "GOLD",
        ],
        "liquidity" => &[
            "SOFR", "nyfed:SOFR#p99", "EFFR", "fred:IORB", "SRF", "RRP", "RESERVES", "TGA", "treasury:CORP_TAX", "WALCL", "SOMA", "RESERVE_MGMT", "DISCOUNT_WINDOW", "MMF", "DEALER_UST",
            "FXSWAP", "FED_SWAPS", "USD_OP", "USD_OP#bidders", "XCCY_JPY5Y", "XCCY_EUR5Y", SWAP_SPREAD_10Y, SWAP_SPREAD_30Y, "SOFR5Y5Y", "SWAP10Y#trades", "tic:FOREIGN_UST_NET", "NFCI",
            "STLFSI",
        ],
        "rates" => {
            let mut v = strs(&[
                "US3M", "US2Y", "US5Y", "US10Y", "US30Y", "REAL10Y", "BE10Y", "BE5Y5Y", "TERMPREM10Y", "SWAP10Y", SWAP_SPREAD_10Y, SWAP_SPREAD_30Y, "SOFR10Y_ERIS", "treasury:AUCTION_10Y",
                "FOMC_NEXT", FOMC_MOVE,
            ]);
            v.extend(fed_funds_strip(3));
            v.extend(strs(&["ESTR", "ECB_NEXT", "EA10Y", "BOE_NEXT", "UK_OIS2Y", "JGB10Y", "JGB30Y", "BOJ_NEXT", "CGB10Y", "RBA_NEXT", "CORRA_NEXT"]));
            return Some(v);
        }
        "credit" => &[
            "HYOAS", "IGOAS", "BB_OAS", "B_OAS", "CCC_OAS", CCC_MINUS_BB, "HYG", "JNK", "LQD", "BKLN", "BIZD", "KRE", "ARCC_P_NAV|yahoo:ARCC / sec:ARCC#nav", "OBDC_P_NAV|yahoo:OBDC / sec:OBDC#nav",
            "BXSL_P_NAV|yahoo:BXSL / sec:BXSL#nav", "FSK_P_NAV|yahoo:FSK / sec:FSK#nav", "APO", "ARES", "BX", "KKR", "OWL", "CRWV30", "CRWV32", "CRWV32#yield", "APLD30", "WULF30", "CIFR30",
            "finra:KRE#short_interest",
        ],
        "physical" => &[
            "NATGAS", "NG_STORAGE", "NG_STORAGE#change", "NG_STORAGE#vs_5y_avg", "WTI", "CRUDE_STOCKS", "CRUDE_STOCKS#change", "eia:GASOLINE_STOCKS", "eia:DISTILLATE_STOCKS",
            "eia:SPR_STOCKS", "GOLD", "GLD_TONNES", "SGE_GOLD", SGE_PREMIUM, "COPPER", "GSCPI", "mofx:INTERVENTION",
        ],
        "commodities" => &["GOLD", "SILVER", "PLATINUM", "COPPER", "WTI", "BRENT", "NATGAS", "WHEAT", "CORN", "CRUDE_STOCKS"],
        "positioning" => &[
            "COT_ES", "COT_NQ", "COT_ZN", "COT_GOLD", "COT_WTI", "COT_JPY", "COT_EUR", "COT_BTC", "COT_ETH", "COT_VIX", "SPX_GEX", "cboe:QQQ#gex", "cboe:IWM#gex", "cboe:SPX#put_call_oi",
            "cboe:SPX#skew_25d", "cboe:SPX#zero_dte_pct", "FXOPT_USDJPY", "FXOPT_EURUSD", "BTC_ETF_FLOW", "ETH_ETF_FLOW", "BTC#long_short_ratio", "BTC#funding_rate", "finra:SPY",
            "finra:QQQ", "finra:NVDA", "MARGIN_DEBT",
        ],
        "sectors" => &["SPY", "RSP", "QQQ", "IWM", "XLK", "SMH", "XLC", "XLY", "XLF", "XLE", "XLI", "XLV", "XLP", "XLU", "XLRE", "XLB"],
        "megacaps" => &["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "TSM", "ORCL", "INTC", "AMD"],
        "asia" => &[
            "NIKKEI", "TOPIX", "HSI", "HSTECH", "CSI300", "SSEC", "KOSPI", "TAIEX", "NIFTY", "ASX", "USDJPY", "USDCNH", "CNYFIX", CNH_FIX_GAP, "USDKRW", "JGB10Y", "CGB10Y", "SHIBOR3M",
            "CN_MARGIN", "SOUTHBOUND", "CN_BREADTH", "HIBOR", "HK_AGGBAL",
        ],
        _ => return None,
    };
    Some(preset.iter().map(|s| s.to_string()).collect())
}

pub const SWAP_SPREAD_10Y: &str = "SWAP_SPREAD_10Y_BP|(dtcc:SOFR10Y - fred:DGS10) * 100";
pub const SWAP_SPREAD_30Y: &str = "SWAP_SPREAD_30Y_BP|(dtcc:SOFR30Y - fred:DGS30) * 100";
/// Offshore yuan minus the PBoC's fixing, in pips: how far the market sits from the official rate.
pub const CNH_FIX_GAP: &str = "CNH_FIX_GAP_PIPS|(USDCNH - cfets:USDCNY) * 10000";
/// Fed funds OIS from the next FOMC meeting minus EFFR, bp: the move priced for that meeting.
pub const FOMC_MOVE: &str = "FOMC_MOVE_BP|(bsef:FED1 - nyfed:EFFR) * 100";
/// CCC minus BB high yield spread, bp: wider = distress concentrating in the weakest credits.
pub const CCC_MINUS_BB: &str = "CCC_BB_BP|(fred:BAMLH0A3HYC - fred:BAMLH0A1HYBB) * 100";
/// Bitcoin against its realized price (average on-chain cost basis), %: below 0 = holders at a loss.
pub const BTC_VS_REALIZED: &str = "BTC_VS_REALIZED_PCT|(BTC / coinmetrics:BTC#realized_price - 1) * 100";
/// Equal-weight over cap-weight S&P 500: falling = a narrow market.
pub const EQUAL_WEIGHT: &str = "EQW_SPX|yahoo:^SPXEW / yahoo:^GSPC";
/// NYSE advancing minus declining issues, last session.
pub const NYSE_AD: &str = "NYSE_AD|wsj:NYSE_ADVANCERS - wsj:NYSE_DECLINERS";
/// Shanghai gold benchmark in USD per ounce (at the yuan fixing) minus COMEX gold: positive = Chinese buyers pay up.
pub const SGE_PREMIUM: &str = "SGE_PREMIUM_USD|sge:GOLD_FIX_PM * 31.1035 / cfets:USDCNY - GOLD";

/// Flags a board row gets from its latest value: (row label, '>' or '<', level, flag).
pub const LEVEL_FLAGS: &[(&str, char, f64, &str)] = &[
    ("FXSWAP", '>', 1.0, "swap lines above $1bn: offshore dollar stress"),
    ("USD_OP", '>', 1000.0, "ECB dollar operation above $1bn: offshore dollar stress"),
    ("XCCY_JPY5Y", '<', -40.0, "basis beyond -40bp: offshore dollar funding stress"),
    ("XCCY_EUR5Y", '<', -8.0, "basis beyond -8bp: offshore dollar funding stress"),
    ("SWAP10Y#trades", '<', 40.0, "thin swap market"),
    ("FXOPT_USDJPY", '>', 2.0, "heavy hedging against a stronger yen"),
    ("CCC_BB_BP", '>', 1000.0, "distress concentrated in CCCs"),
    ("ARCC_P_NAV", '<', 0.8, "below 80% of NAV"),
    ("OBDC_P_NAV", '<', 0.8, "below 80% of NAV"),
    ("BXSL_P_NAV", '<', 0.8, "below 80% of NAV"),
    ("FSK_P_NAV", '<', 0.8, "below 80% of NAV"),
    ("CRWV32#yield", '>', 15.0, "yield above 15%"),
    ("RBA_NEXT", '>', 0.5, "RBA move priced"),
    ("COR1M", '<', 10.0, "very low implied correlation"),
    ("NYSE_AD", '<', -1500.0, "broad selling"),
    ("BTC_VS_REALIZED_PCT", '<', 0.0, "below realized price: average holder at a loss"),
    ("coinmetrics:BTC#mvrv", '<', 1.0, "MVRV below 1"),
    ("bgeo:BTC#sopr", '<', 1.0, "coins moving at a loss"),
    ("bgeo:BTC#nupl", '<', 0.0, "net unrealized loss"),
    ("coinmetrics:BTC#exchange_netflow", '>', 10_000.0, "large net deposits to exchanges"),
    ("mempool:DIFFICULTY_ADJUSTMENT", '<', -5.0, "miners leaving"),
    ("NG_STORAGE#vs_5y_avg", '<', -150.0, "well below the 5-year average"),
    ("SGE_PREMIUM_USD", '>', 30.0, "Shanghai premium unusual"),
    ("SGE_PREMIUM_USD", '<', -30.0, "Shanghai discount unusual"),
];

/// Implied average fed funds rate for the next `n` months, from CBOT 30-day fed funds futures.
pub fn fed_funds_strip(n: u32) -> Vec<String> {
    const CODES: &[u8] = b"FGHJKMNQUVXZ";
    let now = chrono::Utc::now();
    (0..n)
        .map(|i| {
            let m0 = now.month0() + i;
            let (y, m) = (now.year() + (m0 / 12) as i32, (m0 % 12) as usize);
            let mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][m];
            format!("FF_{mon}{:02}|100 - yahoo:ZQ{}{:02}.CBT", y % 100, CODES[m] as char, y % 100)
        })
        .collect()
}

fn strs(v: &[&str]) -> Vec<String> {
    v.iter().map(|s| s.to_string()).collect()
}

/// The series of each briefing section; the daemon keeps all of them fresh.
pub struct Sections {
    pub main: Vec<String>,
    pub fear: Vec<String>,
    pub liq: Vec<String>,
    pub credit: Vec<String>,
    pub world: Vec<String>,
    pub crypto: Vec<String>,
    pub macro_commodities: Vec<String>,
}

pub fn brief_sections() -> Sections {
    let mut world = strs(&[
        "US10Y", "REAL10Y", "BE10Y", "BE5Y5Y", "TERMPREM10Y", "SWAP10Y", "SOFR10Y_ERIS", "FOMC_NEXT", "ECB_NEXT", "BOE_NEXT", "BOJ_NEXT", "UK_OIS2Y", "RBA_NEXT", "CORRA_NEXT", "EA10Y",
        "JGB10Y", "JGB30Y", "CGB10Y", "CNYFIX", CNH_FIX_GAP, "SHIBOR3M", "CN_MARGIN", "SOUTHBOUND",
    ]);
    world.extend(fed_funds_strip(3));
    Sections {
        main: default_board(),
        fear: strs(&[
            "VIX1D", "VIX9D", "VIX", "VIX3M", "VVIX", "MOVE", "OVX", "DVOL", "CNNFNG", "FNG", "SPX_GEX", "cboe:SPX#skew_25d", "cboe:SPX#put_call_volume", "cboe:SPX#zero_dte_pct", "COR1M", "DSPX",
            NYSE_AD,
        ]),
        liq: strs(&[
            "nyfed:SOFR - fred:IORB", "nyfed:SOFR#p99 - fred:IORB", "(dtcc:SOFR10Y - fred:DGS10) * 100", "(dtcc:SOFR30Y - fred:DGS30) * 100", "SRF", "RRP", "RESERVES", "TGA",
            "DEALER_UST", "SOMA", "RESERVE_MGMT", "DISCOUNT_WINDOW", "MMF", "FXSWAP", "FED_SWAPS", "USD_OP", "XCCY_JPY5Y", "XCCY_EUR5Y", "SOFR5Y5Y", "SWAP10Y#trades", "NFCI", "STABLES",
        ]),
        credit: strs(&[
            "HYOAS", "IGOAS", CCC_MINUS_BB, "HYG", "BKLN", "BIZD", "KRE", "ARCC_P_NAV|yahoo:ARCC / sec:ARCC#nav", "OBDC_P_NAV|yahoo:OBDC / sec:OBDC#nav", "CRWV32", "CRWV32#yield", "OWL",
            "finra:KRE#short_interest",
        ]),
        world,
        crypto: strs(&[
            "BTC#funding_rate", "BTC#open_interest", "BTC#long_short_ratio", "BTC#top_long_short_ratio", "BTC#taker_buy_sell_ratio", "ETH#funding_rate", "deribit:BTC#skew_10pct",
            "deribit:BTC#put_call_volume", "CB_PREMIUM_BP|(coinbase:BTC/USD / okx:BTC/USDT - 1) * 10000", "BTC_ETF_FLOW", "ETH_ETF_FLOW", BTC_VS_REALIZED, "coinmetrics:BTC#mvrv",
            "coinmetrics:BTC#exchange_netflow", "bgeo:BTC#sopr", "bgeo:BTC#nupl", "deribit:BTC#max_pain", "deribit:BTC#option_oi", "llama:PERP_OI", "llama:DEX_VOLUME",
            "coingecko:BTC_TREASURY_TOTAL",
        ]),
        macro_commodities: strs(&[
            "CPI_NOWCAST", "CORE_CPI_NOWCAST", "NG_STORAGE#vs_5y_avg", "CRUDE_STOCKS#change", "GLD_TONNES", SGE_PREMIUM, "GSCPI", "nyfedres:SCE_INFL_1Y", "imf:COFER_USD_SHARE",
            "mofx:INTERVENTION",
        ]),
    }
}

pub fn board_names() -> Vec<String> {
    let mut v: Vec<String> = ["default", "crypto", "onchain", "macro", "global", "fear", "liquidity", "rates", "credit", "commodities", "physical", "positioning", "sectors", "megacaps", "asia"]
        .iter().map(|s| s.to_string()).collect();
    for k in get().boards.keys() {
        if !v.contains(k) {
            v.push(k.clone());
        }
    }
    v
}

pub fn record_specs() -> Vec<RecordSpec> {
    if let Some(r) = &get().record {
        return r.clone();
    }
    [
        ("hyperliquid:BTC#open_interest", "5m"),
        ("hyperliquid:ETH#open_interest", "5m"),
        ("deribit:BTC#put_call_oi", "15m"),
        ("deribit:BTC#put_call_volume", "15m"),
        ("deribit:BTC#skew_10pct", "15m"),
        ("deribit:BTC#atm_iv", "15m"),
        ("cboe:SPX#gex", "1h"),
        ("cboe:SPX#put_call_volume", "1h"),
        ("cboe:SPX#skew_25d", "1h"),
        ("eastmoney:BREADTH", "30m"),
    ]
    .iter()
    .map(|(i, e)| RecordSpec { id: i.to_string(), every: e.to_string() })
    .collect()
}

pub fn liquidation_families() -> Vec<String> {
    get().liquidations.clone().unwrap_or_else(|| vec!["BTC-USDT".into(), "ETH-USDT".into(), "SOL-USDT".into()])
}
