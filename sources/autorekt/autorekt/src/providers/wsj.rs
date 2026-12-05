//! Market breadth from the Wall Street Journal markets diary: issues advancing and declining,
//! new 52-week highs and lows, and volume in advancing and declining issues, for the NYSE and
//! Nasdaq. `wsj:NYSE_ADVANCERS` (also `_DECLINERS`, `_NEW_HIGHS`, `_NEW_LOWS`, `_UP_VOLUME`,
//! `_DOWN_VOLUME`, and the same for `NASDAQ_`). The diary is a snapshot of the latest session
//! only, so each fetched snapshot is kept on disk by date: history starts with the first query
//! and has gaps on days nobody asked.

use super::*;
use crate::http::get_json;
use chrono::NaiveDate;
use serde_json::Value;
use std::collections::BTreeMap;

pub struct Wsj;

const URL: &str = "https://www.wsj.com/market-data/stocks/marketsdiary?id=%7B%22application%22%3A%22WSJ%22%2C%22marketsDiaryType%22%3A%22overview%22%7D&type=mdc_marketsdiary";

/// (set label, row name, series suffix, divisor)
const FIELDS: &[(&str, &str, &str, f64)] = &[
    ("Issues", "Advancing", "ADVANCERS", 1.0),
    ("Issues", "Declining", "DECLINERS", 1.0),
    ("Issues At", "New Highs", "NEW_HIGHS", 1.0),
    ("Issues At", "New Lows", "NEW_LOWS", 1.0),
    ("Share Volume", "Advancing", "UP_VOLUME", 1e6),
    ("Share Volume", "Declining", "DOWN_VOLUME", 1e6),
];

fn dir() -> std::path::PathBuf {
    crate::config::home().join("cache").join("wsj")
}

/// The session date and every series value of one diary snapshot.
fn parse(v: &Value) -> Result<(NaiveDate, BTreeMap<String, f64>)> {
    let d = &v["data"];
    let stamp = d["timestamp"].as_str().unwrap_or("");
    let date = stamp.split_whitespace().last().and_then(|s| NaiveDate::parse_from_str(s, "%m/%d/%y").ok()).ok_or_else(|| anyhow::anyhow!("wsj: unexpected diary timestamp '{stamp}'"))?;
    let sets = d["instrumentSets"].as_array().ok_or_else(|| anyhow::anyhow!("wsj: diary has no instrumentSets"))?;
    let mut out = BTreeMap::new();
    for (set, row, suffix, div) in FIELDS {
        let r = sets
            .iter()
            .filter(|s| s["headerFields"][0]["label"] == *set)
            .flat_map(|s| s["instruments"].as_array().into_iter().flatten())
            .find(|r| r["name"] == *row)
            .ok_or_else(|| anyhow::anyhow!("wsj: diary row '{set} / {row}' missing"))?;
        for exchange in ["NYSE", "NASDAQ"] {
            let text = r[exchange].as_str().unwrap_or("");
            let n: f64 = text.replace(',', "").parse().map_err(|_| anyhow::anyhow!("wsj: '{set} / {row}' for {exchange} is '{text}'"))?;
            out.insert(format!("{exchange}_{suffix}"), n / div);
        }
    }
    Ok((date, out))
}

/// Fetch the current snapshot (at most every ten minutes) and store it under its session date.
async fn snapshot() -> Result<()> {
    let latest = dir().join("latest");
    if read_fresh(&latest, 600).is_some() {
        return Ok(());
    }
    let v: Value = get_json(URL).await?;
    let (date, values) = parse(&v)?;
    std::fs::create_dir_all(dir())?;
    std::fs::write(dir().join(format!("{date}.json")), serde_json::to_string(&values)?)?;
    std::fs::write(&latest, date.to_string())?;
    Ok(())
}

/// Every stored day of one series.
async fn series(symbol: &str) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let known = FIELDS.iter().any(|f| ["NYSE", "NASDAQ"].iter().any(|e| format!("{e}_{}", f.2) == s));
    if !known {
        bail!("wsj: unknown series '{symbol}' (NYSE_ or NASDAQ_ followed by ADVANCERS, DECLINERS, NEW_HIGHS, NEW_LOWS, UP_VOLUME, DOWN_VOLUME)");
    }
    snapshot().await?;
    let mut pts = vec![];
    for e in std::fs::read_dir(dir())?.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        let Some(d) = name.strip_suffix(".json").and_then(|d| NaiveDate::parse_from_str(d, "%Y-%m-%d").ok()) else { continue };
        let m: BTreeMap<String, f64> = serde_json::from_slice(&std::fs::read(e.path())?)?;
        if let Some(v) = m.get(&s) {
            pts.push(MetricPoint { timestamp: day_ms(d), value: *v });
        }
    }
    pts.sort_by_key(|p| p.timestamp);
    Ok(pts)
}

#[async_trait]
impl Provider for Wsj {
    fn id(&self) -> &'static str {
        "wsj"
    }
    fn describe(&self) -> &'static str {
        "WSJ markets diary: NYSE and Nasdaq advancers, decliners, new highs and lows (breadth)"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let unit = if s.to_uppercase().ends_with("VOLUME") { "shares, mn; " } else { "issues; " };
        vec![format!("{unit}snapshot of the last session, history accumulates from the first query")]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol).await?, "")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("NYSE_ADVANCERS", "NYSE advancing issues, market breadth (advance/decline), daily snapshot"),
            ("NYSE_DECLINERS", "NYSE declining issues, market breadth (advance/decline), daily snapshot"),
            ("NYSE_NEW_HIGHS", "NYSE new 52-week highs, market breadth, daily snapshot"),
            ("NYSE_NEW_LOWS", "NYSE new 52-week lows, market breadth, daily snapshot"),
            ("NYSE_UP_VOLUME", "NYSE volume in advancing issues, mn shares, daily snapshot"),
            ("NYSE_DOWN_VOLUME", "NYSE volume in declining issues, mn shares, daily snapshot"),
            ("NASDAQ_ADVANCERS", "Nasdaq advancing issues, market breadth (advance/decline), daily snapshot"),
            ("NASDAQ_DECLINERS", "Nasdaq declining issues, market breadth (advance/decline), daily snapshot"),
            ("NASDAQ_NEW_HIGHS", "Nasdaq new 52-week highs, market breadth, daily snapshot"),
            ("NASDAQ_NEW_LOWS", "Nasdaq new 52-week lows, market breadth, daily snapshot"),
            ("NASDAQ_UP_VOLUME", "Nasdaq volume in advancing issues, mn shares, daily snapshot"),
            ("NASDAQ_DOWN_VOLUME", "Nasdaq volume in declining issues, mn shares, daily snapshot"),
        ];
        Ok(list_static("wsj", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_diary() {
        let set = |label: &str, rows: &str| format!(r#"{{"headerFields":[{{"value":"name","label":"{label}"}}],"instruments":[{rows}]}}"#);
        let v: Value = serde_json::from_str(&format!(
            r#"{{"data":{{"instrumentSets":[{},{},{}],"timestamp":"1:10 PM EST 12/03/26"}}}}"#,
            set("Issues", r#"{"name":"Advancing","NASDAQ":"2,297","NYSE":"1,098"},{"name":"Declining","NASDAQ":"2,348","NYSE":"1,616"}"#),
            set("Issues At", r#"{"name":"New Highs","NASDAQ":"99","NYSE":"31"},{"name":"New Lows","NASDAQ":"179","NYSE":"86"}"#),
            set("Share Volume", r#"{"name":"Advancing","NASDAQ":"5,000,517,851","NYSE":"1,007,674,672"},{"name":"Declining","NASDAQ":"2,195,199,468","NYSE":"1,435,504,468"}"#),
        ))
        .unwrap();
        let (d, m) = parse(&v).unwrap();
        assert_eq!(d, NaiveDate::from_ymd_opt(2026, 12, 3).unwrap());
        assert_eq!((m["NYSE_ADVANCERS"], m["NASDAQ_DECLINERS"], m["NYSE_NEW_LOWS"]), (1098.0, 2348.0, 86.0));
        assert!((m["NASDAQ_UP_VOLUME"] - 5000.517851).abs() < 1e-9);
        assert!(parse(&serde_json::json!({"data": {"timestamp": "1:10 PM EST 12/03/26", "instrumentSets": []}})).is_err());
    }
}
