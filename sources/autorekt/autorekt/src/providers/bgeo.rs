//! BGeometrics free bitcoin on-chain API (bitcoin-data.com, no key): `bgeo:BTC#nupl` (net
//! unrealized profit/loss as a share of market cap; the bare id), `#sopr` (spent output profit
//! ratio), `#sth_realized_price` and `#lth_realized_price` (cost basis of short- and long-term
//! holders, USD) and `#mvrv_zscore`. Daily, about four years. The free tier allows 15 requests a
//! day and serves these metrics 7 days delayed, so each metric is requested at most once per UTC
//! day, its whole response is kept on disk, and a refused request is not retried that day.

use super::*;
use crate::http::{client, num};
use serde_json::Value;
use std::path::Path;

pub struct Bgeo;

/// (metric, API endpoint, what it is)
const METRICS: &[(&str, &str, &str)] = &[
    ("nupl", "nupl", "net unrealized profit/loss (NUPL), share of market cap"),
    ("sopr", "sopr", "spent output profit ratio (SOPR): above 1 = coins moved at a profit"),
    ("sth_realized_price", "sth-realized-price", "short-term holder realized price (cost basis), USD"),
    ("lth_realized_price", "lth-realized-price", "long-term holder realized price (cost basis), USD"),
    ("mvrv_zscore", "mvrv-zscore", "MVRV z-score: (market cap - realized cap) / std of market cap"),
];

fn fetched_today(p: &Path) -> bool {
    std::fs::metadata(p).and_then(|m| m.modified()).is_ok_and(|t| chrono::DateTime::<chrono::Utc>::from(t).date_naive() == chrono::Utc::now().date_naive())
}

/// One endpoint's full response: from disk when fetched today, else at most one live request a day.
async fn body(endpoint: &str) -> Result<String> {
    // One at a time, so a board's quote and history of one metric share a single request.
    static LOCK: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());
    let _turn = LOCK.lock().await;
    let dir = crate::config::home().join("cache").join("bgeo");
    let (data, tried) = (dir.join(format!("{endpoint}.json")), dir.join(format!("{endpoint}.tried")));
    if fetched_today(&data) {
        return Ok(std::fs::read_to_string(&data)?);
    }
    if fetched_today(&tried) {
        bail!("bgeo: today's request for {endpoint} already failed; the free tier allows 15 requests a day, so it is tried again after 00:00 UTC");
    }
    std::fs::create_dir_all(&dir)?;
    std::fs::write(&tried, "")?;
    let r = client().get(format!("https://api.bitcoin-data.com/v1/{endpoint}")).send().await?;
    let status = r.status().as_u16();
    let text = r.text().await?;
    if status != 200 {
        let snippet: String = text.chars().take(200).collect();
        bail!("bgeo: HTTP {status} from bitcoin-data.com for {endpoint} (free tier: 10 requests an hour, 15 a day); not retried until tomorrow\n  {snippet}");
    }
    std::fs::write(&data, &text)?;
    Ok(text)
}

/// Rows of `{"d": "2026-11-26", "unixTs": ..., "<metric>": value}`; days without a value are skipped.
fn parse(text: &str) -> Result<Vec<MetricPoint>> {
    let rows: Vec<serde_json::Map<String, Value>> = serde_json::from_str(text).map_err(|e| anyhow::anyhow!("bgeo: unexpected response: {e}\n  {}", text.chars().take(200).collect::<String>()))?;
    let mut pts = Vec::new();
    for r in &rows {
        let vals: Vec<&Value> = r.iter().filter(|(k, _)| !matches!(k.as_str(), "d" | "unixTs")).map(|(_, v)| v).collect();
        let (Some(d), [v]) = (r.get("d").and_then(|d| d.as_str()), vals.as_slice()) else { bail!("bgeo: unexpected row {r:?}") };
        if let Some(value) = num(v) {
            pts.push(MetricPoint { timestamp: day_ms(chrono::NaiveDate::parse_from_str(d, "%Y-%m-%d")?), value });
        }
    }
    Ok(pts)
}

async fn series(symbol: &str, metric: &str) -> Result<Vec<MetricPoint>> {
    if !symbol.eq_ignore_ascii_case("BTC") {
        bail!("bgeo: only BTC is covered (bgeo:BTC#nupl)");
    }
    let (_, endpoint, _) = METRICS.iter().find(|m| m.0 == metric).ok_or_else(|| anyhow::anyhow!("bgeo: unknown metric '{metric}' (supported: {})", METRICS.iter().map(|m| m.0).collect::<Vec<_>>().join(", ")))?;
    parse(&body(endpoint).await?)
}

#[async_trait]
impl Provider for Bgeo {
    fn id(&self) -> &'static str {
        "bgeo"
    }
    fn describe(&self) -> &'static str {
        "BGeometrics: bitcoin NUPL, SOPR, short/long-term holder realized price, MVRV z-score, daily, 7 days delayed"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["nupl", "sopr", "sth_realized_price", "lth_realized_price", "mvrv_zscore"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let unit = if s.ends_with("_price") { "USD, " } else { "" };
        vec![format!("{unit}daily, 7 days delayed")]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, "nupl").await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, "nupl").await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, metric).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let items: Vec<(String, String)> = METRICS.iter().map(|(m, _, what)| (format!("BTC#{m}"), format!("bitcoin {what}, on-chain, daily, 7 days delayed"))).collect();
        let refs: Vec<(&str, &str)> = items.iter().map(|(a, b)| (a.as_str(), b.as_str())).collect();
        Ok(list_static("bgeo", &refs, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_rows() {
        let pts = parse(r#"[{"d":"2026-11-25","unixTs":1795564800,"nupl":0.1234},{"d":"2026-11-26","unixTs":1795651200,"nupl":null}]"#).unwrap();
        assert_eq!(pts.len(), 1);
        assert_eq!(pts[0].value, 0.1234);
        assert!(parse(r#"{"error":"limit"}"#).is_err());
        assert!(parse(r#"[{"d":"2026-11-25","a":1,"b":2}]"#).is_err());
    }
}
