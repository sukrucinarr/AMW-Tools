//! Coin Metrics community API (free, no key): daily on-chain statistics of `coinmetrics:BTC` and
//! `coinmetrics:ETH`. The bare id is MVRV, since the price itself is on every exchange. Metrics:
//! `#mvrv`, `#realized_price` and `#realized_cap` (USD), `#exchange_inflow`, `#exchange_outflow`,
//! `#exchange_netflow` (inflow minus outflow) and `#exchange_reserve` (coins on exchange wallets),
//! `#active_addresses`, `#tx_count`, `#hashrate` (EH/s, BTC only), `#fees` and `#supply` (coins).
//! The free tier has no realized cap, so it is derived from two free metrics: realized cap =
//! CapMrktCurUSD / CapMVRVCur, and realized price = realized cap / SplyCur. One value per UTC
//! day, published the next day around 01:00-05:00 UTC; exchange flows and reserves are "flash"
//! values, preliminary and revised later.

use super::*;
use crate::http::{get_json, num};
use serde_json::Value;

pub struct Coinmetrics;

const BASE: &str = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics";
const FIELDS: &str = "CapMrktCurUSD,CapMVRVCur,SplyCur,SplyExNtv,FlowInExNtv,FlowOutExNtv,HashRate,AdrActCnt,TxCnt,FeeTotNtv";
/// Each fetch covers at least this many days, so boards and quotes share one cached response.
const MIN_DAYS: i64 = 400;

const METRICS: &[(&str, &str)] = &[
    ("mvrv", "MVRV ratio: market value / realized value (on-chain valuation)"),
    ("realized_price", "realized price, USD: on-chain cost basis, realized cap / supply"),
    ("realized_cap", "realized cap, USD: coins valued at the price they last moved"),
    ("exchange_inflow", "exchange inflow per day, coins deposited to exchanges"),
    ("exchange_outflow", "exchange outflow per day, coins withdrawn from exchanges"),
    ("exchange_netflow", "exchange netflow per day, inflow minus outflow, coins"),
    ("exchange_reserve", "exchange reserve, coins held on exchange wallets (balance)"),
    ("active_addresses", "active addresses per day"),
    ("tx_count", "transaction count per day"),
    ("hashrate", "hash rate, EH/s, daily mean (mining)"),
    ("fees", "transaction fees paid per day, coins"),
    ("supply", "circulating supply, coins"),
];

/// One metric's value from a day's row.
fn value(row: &Value, metric: &str) -> Option<f64> {
    let f = |k: &str| num(&row[k]);
    Some(match metric {
        "mvrv" => f("CapMVRVCur")?,
        "realized_cap" => f("CapMrktCurUSD")? / f("CapMVRVCur")?,
        "realized_price" => f("CapMrktCurUSD")? / f("CapMVRVCur")? / f("SplyCur")?,
        "exchange_inflow" => f("FlowInExNtv")?,
        "exchange_outflow" => f("FlowOutExNtv")?,
        "exchange_netflow" => f("FlowInExNtv")? - f("FlowOutExNtv")?,
        "exchange_reserve" => f("SplyExNtv")?,
        "active_addresses" => f("AdrActCnt")?,
        "tx_count" => f("TxCnt")?,
        "hashrate" => f("HashRate")? / 1e6,
        "fees" => f("FeeTotNtv")?,
        "supply" => f("SplyCur")?,
        _ => return None,
    })
}

fn row_ts(row: &Value) -> Option<i64> {
    Some(day_ms(chrono::NaiveDate::parse_from_str(row["time"].as_str()?.get(..10)?, "%Y-%m-%d").ok()?))
}

#[derive(serde::Serialize, serde::Deserialize)]
struct Cache {
    start: i64,
    rows: Vec<Value>,
}

/// Daily rows of one asset from `start` on, cached on disk. The cache is used while it reaches
/// back far enough and either holds yesterday's row or is under an hour old.
async fn rows(asset: &str, start: i64) -> Result<Vec<Value>> {
    let path = crate::config::home().join("cache").join("coinmetrics").join(format!("{asset}.json"));
    let cache: Option<Cache> = std::fs::read_to_string(&path).ok().and_then(|t| serde_json::from_str(&t).ok());
    let start = start.min(now_ms() - MIN_DAYS * DAY_MS);
    if let Some(c) = &cache {
        let yesterday = day_ms(chrono::Utc::now().date_naive()) - DAY_MS;
        let complete = c.rows.last().and_then(row_ts).is_some_and(|t| t >= yesterday);
        let recent = std::fs::metadata(&path).and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok()).is_some_and(|d| d.as_secs() < 3600);
        if c.start <= start && (complete || recent) {
            return Ok(c.rows.clone());
        }
    }
    let start = cache.map_or(start, |c| c.start.min(start));
    let from = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().format("%Y-%m-%d");
    let mut url = format!("{BASE}?assets={asset}&metrics={FIELDS}&frequency=1d&start_time={from}&page_size=10000");
    let mut rows = Vec::new();
    for _ in 0..20 {
        let v: Value = get_json(&url).await?;
        rows.extend(v["data"].as_array().cloned().unwrap_or_default());
        match v["next_page_url"].as_str() {
            Some(next) => url = next.to_string(),
            None => break,
        }
    }
    std::fs::create_dir_all(path.parent().unwrap())?;
    std::fs::write(&path, serde_json::to_string(&Cache { start, rows: rows.clone() })?)?;
    Ok(rows)
}

async fn series(symbol: &str, metric: &str, start: i64) -> Result<Vec<MetricPoint>> {
    if !METRICS.iter().any(|(m, _)| *m == metric) {
        bail!("coinmetrics: unknown metric '{metric}' (supported: {})", METRICS.iter().map(|m| m.0).collect::<Vec<_>>().join(", "));
    }
    let pts: Vec<MetricPoint> = rows(&symbol.to_lowercase(), start).await?.iter().filter_map(|r| Some(MetricPoint { timestamp: row_ts(r)?, value: value(r, metric)? })).collect();
    if pts.is_empty() {
        bail!("coinmetrics: no {metric} data for {symbol}");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for Coinmetrics {
    fn id(&self) -> &'static str {
        "coinmetrics"
    }
    fn describe(&self) -> &'static str {
        "Coin Metrics community data: BTC and ETH on-chain MVRV, realized price, exchange flows and reserves, activity, daily"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["mvrv", "realized_price", "realized_cap", "exchange_inflow", "exchange_outflow", "exchange_netflow", "exchange_reserve", "active_addresses", "tx_count", "hashrate", "fees", "supply"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let (asset, metric) = s.split_once('#').unwrap_or((s, "mvrv"));
        let a = asset.to_uppercase();
        let what = match metric {
            "mvrv" => "market value / realized value: below 1 = the average coin is held at a loss".to_string(),
            "realized_price" => "USD, average price at which coins last moved (realized cap / supply)".into(),
            "realized_cap" => "USD, market cap / MVRV".into(),
            "exchange_inflow" | "exchange_outflow" | "exchange_reserve" => format!("{a}, flash: preliminary, revised later"),
            "exchange_netflow" => format!("{a}, positive = net deposits to exchanges; flash: preliminary, revised later"),
            "hashrate" => "EH/s".into(),
            "fees" | "supply" => a,
            _ => String::new(),
        };
        [what, "daily, previous UTC day".into()].into_iter().filter(|n| !n.is_empty()).collect()
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, "mvrv", lookback(tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, "mvrv", now_ms() - 14 * DAY_MS).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, metric, lookback(tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let f = filter.map(|s| s.to_lowercase());
        let mut out = Vec::new();
        for (asset, name) in [("BTC", "bitcoin"), ("ETH", "ether")] {
            // Ether has had no hash rate since it moved to proof of stake in 2022.
            for (m, what) in METRICS.iter().filter(|(m, _)| asset == "BTC" || *m != "hashrate") {
                let (id, note) = (format!("coinmetrics:{asset}#{m}"), format!("{name} {what}, on-chain, daily"));
                if f.as_ref().map_or(true, |f| id.to_lowercase().contains(f) || note.to_lowercase().contains(f)) {
                    out.push(MarketInfo { id, kind: "series".into(), note: Some(note) });
                }
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn derives_realized_values() {
        let row: Value = serde_json::json!({"time": "2026-12-02T00:00:00.000000000Z", "CapMrktCurUSD": "1200", "CapMVRVCur": "1.2", "SplyCur": "10", "FlowInExNtv": "5", "FlowOutExNtv": "7", "HashRate": "1000000000", "TxCnt": null});
        assert_eq!(value(&row, "realized_cap"), Some(1000.0));
        assert_eq!(value(&row, "realized_price"), Some(100.0));
        assert_eq!(value(&row, "exchange_netflow"), Some(-2.0));
        assert_eq!(value(&row, "hashrate"), Some(1000.0));
        assert_eq!(value(&row, "tx_count"), None);
        assert_eq!(row_ts(&row), Some(day_ms(chrono::NaiveDate::from_ymd_opt(2026, 12, 2).unwrap())));
    }
}
