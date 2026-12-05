//! DefiLlama (no key). Stablecoin supply (daily): `llama:stablecoins` (all USD-pegged, USD) or a
//! single coin by symbol, `llama:USDT`, `llama:USDC`. Growing supply = fresh dollars entering
//! crypto; shrinking = redemptions (liquidity leaving).
//!
//! Daily totals across what DefiLlama tracks, USD: `llama:DEX_VOLUME` (on-chain spot DEX
//! volume), `llama:PERP_OI` (open interest on on-chain perp exchanges such as Hyperliquid),
//! `llama:FEES_24H` (fees paid by users of DeFi protocols and chains); the current UTC day is left
//! out until it is complete. Exchange wallet balances from DefiLlama's tracking of known exchange
//! addresses: `llama:CEX_BALANCE#binance` (major USD stablecoins, USD), `llama:CEX_BTC#binance`
//! (BTC and WBTC, coins), `llama:CEX_ETH#binance` (ETH and WETH, coins); the metric is the
//! exchange's DefiLlama slug (binance, okx, bybit, bitfinex...), fetched at most once a day.

use super::*;
use crate::http::{get_json, get_text, num};
use serde::Deserialize;
use serde_json::Value;

pub struct Llama;
const BASE: &str = "https://stablecoins.llama.fi";
const API: &str = "https://api.llama.fi";

async fn coin_id(symbol: &str) -> Result<String> {
    let v: Value = get_json(&format!("{BASE}/stablecoins?includePrices=false")).await?;
    v["peggedAssets"]
        .as_array()
        .cloned()
        .unwrap_or_default()
        .iter()
        .filter(|x| x["symbol"].as_str().map_or(false, |s| s.eq_ignore_ascii_case(symbol)))
        .max_by(|a, b| num(&a["circulating"]["peggedUSD"]).unwrap_or(0.0).partial_cmp(&num(&b["circulating"]["peggedUSD"]).unwrap_or(0.0)).unwrap())
        .and_then(|x| x["id"].as_str().map(|s| s.to_string()))
        .ok_or_else(|| anyhow::anyhow!("llama: unknown stablecoin '{symbol}'"))
}

async fn stablecoins(symbol: &str) -> Result<Vec<MetricPoint>> {
    let url = if symbol.eq_ignore_ascii_case("stablecoins") || symbol.eq_ignore_ascii_case("all") {
        format!("{BASE}/stablecoincharts/all")
    } else {
        format!("{BASE}/stablecoincharts/all?stablecoin={}", coin_id(symbol).await?)
    };
    let v: Vec<Value> = get_json(&url).await?;
    Ok(v.iter()
        .filter_map(|x| Some(MetricPoint { timestamp: num(&x["date"])? as i64 * 1000, value: num(&x["totalCirculatingUSD"]["peggedUSD"]).or(num(&x["totalCirculating"]["peggedUSD"]))? }))
        .collect())
}

/// A daily overview total (`dexs`, `open-interest`, `fees`), complete days only; cached an hour.
async fn overview(kind: &str) -> Result<Vec<MetricPoint>> {
    let url = format!("{API}/overview/{kind}?excludeTotalDataChartBreakdown=true");
    // Keep only the daily chart of [unix seconds, value] pairs: the full response is megabytes.
    let fetch = async { Ok(serde_json::from_str::<Value>(&get_text(&url).await?)?["totalDataChart"].to_string().into_bytes()) };
    let chart: Value = serde_json::from_slice(&cached(&format!("llama/{kind}.json"), 3600, fetch).await?)?;
    let today = day_ms(chrono::Utc::now().date_naive());
    let pts: Vec<MetricPoint> = chart.as_array().into_iter().flatten().filter_map(|x| Some(MetricPoint { timestamp: x[0].as_i64()? * 1000, value: num(&x[1])? })).filter(|p| p.timestamp < today).collect();
    if pts.is_empty() {
        bail!("llama: no totalDataChart in the {kind} overview");
    }
    Ok(pts)
}

/// The balances read from an exchange's daily token map; other tokens are skipped while parsing.
#[derive(Deserialize)]
#[serde(rename_all = "UPPERCASE")]
struct Bal {
    btc: Option<f64>,
    wbtc: Option<f64>,
    eth: Option<f64>,
    weth: Option<f64>,
    usdt: Option<f64>,
    usdt0: Option<f64>,
    usdc: Option<f64>,
    fdusd: Option<f64>,
    usd1: Option<f64>,
    dai: Option<f64>,
    usde: Option<f64>,
    tusd: Option<f64>,
    rlusd: Option<f64>,
    pyusd: Option<f64>,
    busd: Option<f64>,
}

#[derive(Deserialize)]
struct Day {
    date: f64,
    tokens: Bal,
}

#[derive(Deserialize)]
struct Cex {
    tokens: Vec<Day>,
    #[serde(rename = "tokensInUsd")]
    usd: Vec<Day>,
}

/// Per day: [time ms, stablecoins USD, BTC, ETH].
fn cex_summary(text: &str) -> Result<Vec<[f64; 4]>> {
    let c: Cex = serde_json::from_str(text).map_err(|e| anyhow::anyhow!("llama: unexpected exchange response: {e}"))?;
    let stables: std::collections::BTreeMap<i64, f64> = c
        .usd
        .iter()
        .map(|d| {
            let b = &d.tokens;
            let sum = [b.usdt, b.usdt0, b.usdc, b.fdusd, b.usd1, b.dai, b.usde, b.tusd, b.rlusd, b.pyusd, b.busd].iter().flatten().sum();
            (d.date as i64, sum)
        })
        .collect();
    Ok(c.tokens
        .iter()
        .filter_map(|d| {
            let b = &d.tokens;
            Some([d.date * 1000.0, *stables.get(&(d.date as i64))?, b.btc.unwrap_or(0.0) + b.wbtc.unwrap_or(0.0), b.eth.unwrap_or(0.0) + b.weth.unwrap_or(0.0)])
        })
        .collect())
}

async fn cex(symbol: &str, exchange: &str) -> Result<Vec<MetricPoint>> {
    let col = match symbol {
        "CEX_BALANCE" => 1,
        "CEX_BTC" => 2,
        "CEX_ETH" => 3,
        _ => unreachable!(),
    };
    let slug = if exchange.eq_ignore_ascii_case("binance") { "binance-cex".to_string() } else { exchange.to_lowercase() };
    // The full response is tens of MB: keep only the daily summary, and fetch it once a day.
    let fetch = async { Ok(serde_json::to_vec(&cex_summary(&get_text(&format!("{API}/protocol/{slug}")).await?)?)?) };
    let days: Vec<[f64; 4]> = serde_json::from_slice(&cached(&format!("llama/cex-{slug}.json"), 86_400, fetch).await?)?;
    if days.is_empty() {
        bail!("llama: no wallet balances for exchange '{exchange}' (a DefiLlama CEX slug such as binance, okx, bybit, bitfinex)");
    }
    Ok(days.iter().map(|d| MetricPoint { timestamp: d[0] as i64, value: d[col] }).collect())
}

async fn series(symbol: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    match (s.as_str(), metric) {
        ("DEX_VOLUME", None) => overview("dexs").await,
        ("PERP_OI", None) => overview("open-interest").await,
        ("FEES_24H", None) => overview("fees").await,
        ("CEX_BALANCE" | "CEX_BTC" | "CEX_ETH", Some(ex)) => cex(&s, ex).await,
        ("CEX_BALANCE" | "CEX_BTC" | "CEX_ETH", None) => bail!("llama: name the exchange as the metric, e.g. llama:{s}#binance"),
        (_, Some(m)) => bail!("llama: {symbol} has no metric '{m}'"),
        _ => stablecoins(symbol).await,
    }
}

#[async_trait]
impl Provider for Llama {
    fn id(&self) -> &'static str {
        "llama"
    }
    fn describe(&self) -> &'static str {
        "DefiLlama: stablecoin supply, DEX volume, perp DEX open interest, DeFi fees, exchange wallet balances (daily)"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.to_uppercase();
        vec![match s.split('#').next().unwrap_or("") {
            "CEX_BALANCE" => "USD in major stablecoins on the exchange's known wallets, daily".into(),
            "CEX_BTC" => "BTC (incl. WBTC) on the exchange's known wallets, daily".into(),
            "CEX_ETH" => "ETH (incl. WETH) on the exchange's known wallets, daily".into(),
            "DEX_VOLUME" | "FEES_24H" => "USD per day, previous UTC day".into(),
            "PERP_OI" => "USD, previous UTC day".into(),
            _ => "daily, USD".into(),
        }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        let pts = series(symbol, None).await?;
        let mut bars: Vec<Bar> = pts.into_iter().map(|p| Bar::point(p.timestamp, p.value)).collect();
        if tf.secs > 86400 {
            bars = resample(&bars, tf);
        }
        let r = Range { start: range.start.or_else(|| Some(range.end_ms() - tf.secs.max(86400) * 1000 * range.limit as i64)), ..range };
        Ok(finish(bars, r))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let pts = series(symbol, None).await?;
        let last = pts.last().ok_or_else(|| anyhow::anyhow!("llama: no data"))?;
        let prev = pts.len().checked_sub(2).map(|i| pts[i].value);
        Ok(Ticker { symbol: symbol.into(), timestamp: last.timestamp, last: last.value, open: prev, ..Default::default() })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("stablecoins", "total USD stablecoin supply, daily; also llama:USDT, llama:USDC"),
            ("DEX_VOLUME", "on-chain DEX spot trading volume per day, USD"),
            ("PERP_OI", "open interest on on-chain perp exchanges (Hyperliquid...), USD, daily"),
            ("FEES_24H", "fees paid by DeFi protocol and chain users per day, USD"),
            ("CEX_BALANCE#binance", "exchange wallet stablecoin balance (reserve), USD, daily; #okx #bybit #bitfinex"),
            ("CEX_BTC#binance", "exchange wallet BTC balance (reserve), daily; #okx #bybit #bitfinex"),
            ("CEX_ETH#binance", "exchange wallet ETH balance (reserve), daily; #okx #bybit #bitfinex"),
        ];
        Ok(list_static("llama", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn summarizes_exchange_wallets() {
        let text = r#"{"name":"X","chainTvls":{"Ethereum":{}},
            "tokens":[{"date":1796256000,"tokens":{"BTC":600.5,"WBTC":0.5,"WETH":10,"PEPE":1e12}}],
            "tokensInUsd":[{"date":1796256000,"tokens":{"USDT":100,"USDC":50,"BTC":9e9,"U":7}}]}"#;
        assert_eq!(cex_summary(text).unwrap(), vec![[1796256000000.0, 150.0, 601.0, 10.0]]);
        assert!(cex_summary(r#"{"tokens":[]}"#).is_err());
    }
}
