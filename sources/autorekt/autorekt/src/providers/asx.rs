//! ASX RBA Rate Tracker, from ASX 30 Day Interbank Cash Rate futures settlement prices, published
//! each evening. `asx:RBA_NEXT` is the probability (0-1) that the RBA changes the cash rate at its
//! next meeting, by the move its notes name; `asx:CASH_RATE` is the RBA target cash rate, %; and
//! `asx:IB_JUN27` (each month listed, about 18 ahead) is the futures-implied average cash rate for
//! that month, %. The ASX keeps about 15 days of the probability and only the latest strip, so
//! each read keeps that day's snapshot on this machine: history builds up on days it is read.

use super::*;
use crate::http::{get_json, num};
use chrono::NaiveDate;
use serde_json::Value;
use std::collections::BTreeMap;

pub struct Asx;

const BASE: &str = "https://www.asx.com.au/content/dam/asx/data";

/// One settlement day of the tracker.
#[derive(Debug, PartialEq, serde::Serialize, serde::Deserialize)]
struct Snap {
    target: f64,
    meeting: String,
    /// The move the probability is for, in percentage points (-0.25 = a 25bp cut).
    change: f64,
    prob: f64,
    /// Month code (DEC26) → implied yield %.
    strip: BTreeMap<String, f64>,
}

fn date(v: &Value) -> Result<NaiveDate> {
    v.as_str().and_then(|s| NaiveDate::parse_from_str(s, "%Y-%m-%d").ok()).ok_or_else(|| anyhow::anyhow!("asx: unreadable date {v}"))
}

fn field(v: &Value, k: &str) -> Result<f64> {
    num(&v[k]).ok_or_else(|| anyhow::anyhow!("asx: field '{k}' missing"))
}

/// The day's snapshot, and the probability of the days the ASX still lists.
fn parse(text: &Value, exp: &Value, curve: &Value) -> Result<(NaiveDate, Snap, Vec<(NaiveDate, f64)>)> {
    let day = date(&text["Crnt_Stlmnt_Dt"])?;
    if date(&curve["Crnt_Stlmnt_Dt"])? != day {
        bail!("asx: the tracker files disagree on the settlement date");
    }
    let mut hist = Vec::new();
    for d in exp["days"].as_array().ok_or_else(|| anyhow::anyhow!("asx: no probability history"))? {
        hist.push((date(&d["Stlmnt_Dt"])?, field(d, "Prob_Change")? / 100.0));
    }
    let mut strip = BTreeMap::new();
    for m in curve["months"].as_array().ok_or_else(|| anyhow::anyhow!("asx: no yield strip"))? {
        let code = m["Expiry_Month"].as_str().ok_or_else(|| anyhow::anyhow!("asx: unreadable month {m}"))?.replace('-', "").to_uppercase();
        strip.insert(code, field(m, "Implied_Yield")?);
    }
    let prob = hist.iter().find(|(d, _)| *d == day).map(|x| x.1).ok_or_else(|| anyhow::anyhow!("asx: no probability for {day}"))?;
    let meeting = date(&text["Nxt_RBA_Mtng_Dt"])?.to_string();
    Ok((day, Snap { target: field(text, "RBA_Trgt_Cash_Rate")?, meeting, change: field(text, "Ftre_Cash_Rate_Change")?, prob, strip }, hist))
}

/// Fetch the tracker, keep today's snapshot, and return every kept snapshot plus the listed history.
async fn load() -> Result<(BTreeMap<NaiveDate, Snap>, Vec<(NaiveDate, f64)>)> {
    // One fetch serves every series read in the next few minutes (a board reads several).
    static LAST: tokio::sync::Mutex<Option<(std::time::Instant, [Value; 3])>> = tokio::sync::Mutex::const_new(None);
    let mut last = LAST.lock().await;
    if last.as_ref().is_none_or(|(t, _)| t.elapsed().as_secs() > 600) {
        let [a, b, c] = ["dynamic_text", "market_exp", "yield_curve"].map(|f| format!("{BASE}/{f}.csv"));
        let (text, exp, curve) = tokio::try_join!(get_json(&a), get_json(&b), get_json(&c))?;
        *last = Some((std::time::Instant::now(), [text, exp, curve]));
    }
    let [text, exp, curve] = &last.as_ref().unwrap().1;
    let (day, snap, hist) = parse(text, exp, curve)?;
    let dir = crate::config::home().join("cache").join("asx");
    std::fs::create_dir_all(&dir)?;
    std::fs::write(dir.join(format!("{day}.json")), serde_json::to_string(&snap)?)?;
    let mut snaps = BTreeMap::new();
    for e in std::fs::read_dir(&dir)? {
        let p = e?.path();
        if let Some(d) = p.file_stem().and_then(|s| s.to_str()).and_then(|s| NaiveDate::parse_from_str(s, "%Y-%m-%d").ok()) {
            snaps.insert(d, serde_json::from_str(&std::fs::read_to_string(&p)?)?);
        }
    }
    Ok((snaps, hist))
}

async fn series(symbol: &str, start: i64) -> Result<(Vec<MetricPoint>, Option<Snap>)> {
    let s = symbol.to_uppercase();
    let (mut snaps, hist) = load().await?;
    let pts: BTreeMap<NaiveDate, f64> = match s.as_str() {
        "RBA_NEXT" => hist.into_iter().chain(snaps.iter().map(|(d, x)| (*d, x.prob))).collect(),
        "CASH_RATE" => snaps.iter().map(|(d, x)| (*d, x.target)).collect(),
        _ => match s.strip_prefix("IB_") {
            Some(m) => snaps.iter().filter_map(|(d, x)| Some((*d, *x.strip.get(m)?))).collect(),
            None => bail!("asx: unknown series '{symbol}' (RBA_NEXT, CASH_RATE, or a month like IB_JUN27)"),
        },
    };
    let pts: Vec<MetricPoint> = pts.into_iter().map(|(d, value)| MetricPoint { timestamp: day_ms(d), value }).filter(|p| p.timestamp >= start).collect();
    if pts.is_empty() {
        bail!("asx: no {s} values (months listed: {})", snaps.values().last().map(|x| x.strip.keys().cloned().collect::<Vec<_>>().join(" ")).unwrap_or_default());
    }
    Ok((pts, snaps.pop_last().map(|x| x.1)))
}

#[async_trait]
impl Provider for Asx {
    fn id(&self) -> &'static str {
        "asx"
    }
    fn describe(&self) -> &'static str {
        "ASX RBA Rate Tracker: probability of an RBA move at the next meeting, implied monthly cash rate strip"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["ASX 30 Day Interbank Cash Rate futures, previous business day; history kept from each day it is read".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, lookback(tf, range)).await?.0, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let (pts, snap) = series(symbol, now_ms() - 10 * DAY_MS).await?;
        let next = symbol.eq_ignore_ascii_case("RBA_NEXT");
        let mut t = point_ticker(symbol, pts, if next { "probability 0-1" } else { "%" })?;
        if let Some(x) = snap.filter(|_| next) {
            let dir = if x.change < 0.0 { "cut" } else { "hike" };
            t.notes.push(format!("of a {:.0}bp {dir} to {:.2}% at the {} meeting", x.change.abs() * 100.0, x.target + x.change, x.meeting));
        }
        Ok(t)
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("RBA_NEXT", "RBA next meeting: probability (0-1) of a cash rate change, from ASX cash rate futures"),
            ("CASH_RATE", "RBA target cash rate, %"),
            ("IB_JUN27", "RBA cash rate expected for a month (IB_<MON><YY>, about 18 months listed): ASX 30 Day Interbank Cash Rate futures implied yield, %"),
        ];
        Ok(list_static("asx", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_the_tracker() {
        let text = serde_json::json!({"RBA_Trgt_Cash_Rate": 4.85, "Nxt_RBA_Mtng_Dt": "2026-12-08", "Crnt_Stlmnt_Dt": "2026-12-02", "Ftre_Cash_Rate_Change": -0.25});
        let exp = serde_json::json!({"days": [{"Stlmnt_Dt": "2026-12-02", "Prob_No_Change": 97, "Prob_Change": 3}, {"Stlmnt_Dt": "2026-12-01", "Prob_Change": 5}]});
        let curve = serde_json::json!({"Crnt_Stlmnt_Dt": "2026-12-02", "months": [{"Expiry_Month": "Dec-26", "Implied_Yield": 4.845}, {"Expiry_Month": "Jun-27", "Implied_Yield": 4.755}]});
        let (day, snap, hist) = parse(&text, &exp, &curve).unwrap();
        assert_eq!(day, NaiveDate::from_ymd_opt(2026, 12, 2).unwrap());
        assert_eq!((snap.prob, snap.change, snap.strip["JUN27"]), (0.03, -0.25, 4.755));
        assert_eq!(hist.len(), 2);
        let stale = serde_json::json!({"Crnt_Stlmnt_Dt": "2026-12-01", "months": []});
        assert!(parse(&text, &exp, &stale).is_err());
    }
}
