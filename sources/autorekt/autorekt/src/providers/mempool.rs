//! mempool.space bitcoin explorer API (no key). `mempool:HASHRATE` is the network hash rate, the
//! daily mean estimated from blocks found, EH/s. `mempool:DIFFICULTY_ADJUSTMENT` is the expected
//! change in mining difficulty at the next retarget (every 2016 blocks), percent, estimated from
//! recent block times; a current value only.

use super::*;
use crate::http::{get_json, num};
use serde_json::Value;

pub struct Mempool;

const BASE: &str = "https://mempool.space/api/v1";

/// Daily hash rate, EH/s, over the shortest window the API offers that covers `start`.
async fn hashrate(start: i64) -> Result<Vec<MetricPoint>> {
    let days = (now_ms() - start) / DAY_MS;
    let period = [(30, "1m"), (90, "3m"), (180, "6m"), (365, "1y"), (730, "2y"), (1095, "3y")].iter().find(|(d, _)| days <= *d).map_or("all", |p| p.1);
    let v: Value = get_json(&format!("{BASE}/mining/hashrate/{period}")).await?;
    let pts: Vec<MetricPoint> = v["hashrates"].as_array().into_iter().flatten().filter_map(|h| Some(MetricPoint { timestamp: h["timestamp"].as_i64()? * 1000, value: num(&h["avgHashrate"])? / 1e18 })).collect();
    if pts.is_empty() {
        bail!("mempool: no hash rate data");
    }
    Ok(pts)
}

async fn adjustment() -> Result<Value> {
    let v: Value = get_json(&format!("{BASE}/difficulty-adjustment")).await?;
    if num(&v["difficultyChange"]).is_none() {
        bail!("mempool: unexpected difficulty-adjustment response");
    }
    Ok(v)
}

fn unknown(symbol: &str) -> anyhow::Error {
    anyhow::anyhow!("mempool: unknown series '{symbol}' (HASHRATE, DIFFICULTY_ADJUSTMENT)")
}

#[async_trait]
impl Provider for Mempool {
    fn id(&self) -> &'static str {
        "mempool"
    }
    fn describe(&self) -> &'static str {
        "mempool.space: bitcoin hash rate (daily, EH/s) and the expected next difficulty adjustment"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        vec![if s.eq_ignore_ascii_case("HASHRATE") { "EH/s, daily mean estimated from blocks found".into() } else { "% expected at the next retarget, from recent block times".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        match symbol.to_uppercase().as_str() {
            "HASHRATE" => Ok(point_bars(hashrate(lookback(tf, range)).await?, tf, range)),
            "DIFFICULTY_ADJUSTMENT" => Ok(vec![Bar::point(now_ms(), num(&adjustment().await?["difficultyChange"]).unwrap())]),
            _ => Err(unknown(symbol)),
        }
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        match symbol.to_uppercase().as_str() {
            "HASHRATE" => point_ticker(symbol, hashrate(now_ms() - 14 * DAY_MS).await?, ""),
            "DIFFICULTY_ADJUSTMENT" => {
                let v = adjustment().await?;
                let date = v["estimatedRetargetDate"].as_i64().and_then(chrono::DateTime::from_timestamp_millis).map(|d| d.format("%Y-%m-%d").to_string()).unwrap_or_default();
                let notes = vec![format!("retarget about {date}, {} blocks left; previous {:+.2}%", v["remainingBlocks"], num(&v["previousRetarget"]).unwrap_or(f64::NAN))];
                Ok(Ticker { symbol: symbol.into(), timestamp: now_ms(), last: num(&v["difficultyChange"]).unwrap(), notes, ..Default::default() })
            }
            _ => Err(unknown(symbol)),
        }
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("HASHRATE", "bitcoin network hash rate, EH/s, daily (mining)"),
            ("DIFFICULTY_ADJUSTMENT", "bitcoin mining difficulty adjustment expected at the next retarget, %"),
        ];
        Ok(list_static("mempool", LIST, filter))
    }
}
