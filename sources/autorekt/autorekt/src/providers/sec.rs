//! SEC XBRL frames (official filings): net asset value per share of business development
//! companies (BDCs, the listed private credit funds). `sec:ARCC#nav` (bare `sec:ARCC` is the
//! same) is NAV per share in $ at each calendar quarter end, the `NetAssetValuePerShare` fact of
//! 10-Q and 10-K filings, quarterly, 4-6 weeks after quarter end. Price to NAV:
//! `yahoo:ARCC / sec:ARCC#nav`. Tickers map to filers through SEC's company_tickers.json; the SEC
//! requires contact details in each request (`sec_contact` in config.yaml).

use super::*;
use crate::http::client;
use anyhow::Context;
use chrono::{Datelike, NaiveDate};
use serde_json::Value;

pub struct Sec;

const LIST: &[(&str, &str)] = &[
    ("ARCC#nav", "Ares Capital"),
    ("OBDC#nav", "Blue Owl Capital Corp"),
    ("BXSL#nav", "Blackstone Secured Lending"),
    ("FSK#nav", "FS KKR Capital"),
    ("MAIN#nav", "Main Street Capital"),
    ("GBDC#nav", "Golub Capital BDC"),
    ("HTGC#nav", "Hercules Capital"),
    ("TSLX#nav", "Sixth Street Specialty Lending"),
    ("GSBD#nav", "Goldman Sachs BDC"),
    ("OCSL#nav", "Oaktree Specialty Lending"),
    ("PSEC#nav", "Prospect Capital"),
    ("NMFC#nav", "New Mountain Finance"),
    ("MFIC#nav", "MidCap Financial Investment"),
    ("CGBD#nav", "Carlyle Secured Lending"),
    ("TCPC#nav", "BlackRock TCP Capital"),
];

fn dir() -> std::path::PathBuf {
    crate::config::home().join("cache").join("sec")
}

/// A data.sec.gov or www.sec.gov document; None when it does not exist (404).
async fn get(url: &str) -> Result<Option<String>> {
    let r = client().get(url).header("User-Agent", crate::company::sec_agent()?).send().await?;
    match r.status().as_u16() {
        200 => Ok(Some(r.text().await?)),
        404 => Ok(None),
        s => bail!("sec: HTTP {s} for {url}"),
    }
}

/// CIK of a ticker, from SEC's ticker list (downloaded at most once a month).
async fn cik(ticker: &str) -> Result<u64> {
    let path = dir().join("company_tickers.json");
    let text = match read_fresh(&path, 30 * 86_400) {
        Some(b) => String::from_utf8(b)?,
        None => {
            let t = get("https://www.sec.gov/files/company_tickers.json").await?.context("sec: company_tickers.json is missing")?;
            let _ = std::fs::create_dir_all(dir());
            let _ = std::fs::write(&path, &t);
            t
        }
    };
    let v: Value = serde_json::from_str(&text)?;
    v.as_object()
        .and_then(|m| m.values().find(|e| e["ticker"].as_str().is_some_and(|x| x.eq_ignore_ascii_case(ticker))))
        .and_then(|e| e["cik_str"].as_u64())
        .with_context(|| format!("sec: no SEC filer with ticker {ticker}"))
}

/// Calendar quarters (year, quarter) whose last day falls in [start, end].
fn quarters(start: NaiveDate, end: NaiveDate) -> Vec<(i32, u32)> {
    let mut out = vec![];
    let (mut y, mut q) = (start.year(), (start.month() - 1) / 3 + 1);
    loop {
        let last = NaiveDate::from_ymd_opt(y + (q == 4) as i32, if q == 4 { 1 } else { q * 3 + 1 }, 1).unwrap().pred_opt().unwrap();
        if last > end {
            return out;
        }
        if last >= start {
            out.push((y, q));
        }
        (y, q) = if q == 4 { (y + 1, 1) } else { (y, q + 1) };
    }
}

/// One quarter's frame of NAV per share for every filer. Frames of quarters that ended more than
/// half a year ago are kept for good; younger ones (late filers still arriving) for a day.
async fn frame(y: i32, q: u32) -> Result<Option<Value>> {
    let name = format!("CY{y}Q{q}I");
    let path = dir().join(format!("{name}.json"));
    let end = NaiveDate::from_ymd_opt(y, q * 3, 1).unwrap();
    let settled = chrono::Utc::now().date_naive() - end > chrono::Duration::days(200);
    if let Some(b) = read_fresh(&path, if settled { u64::MAX } else { 86_400 }) {
        return Ok(serde_json::from_slice(&b)?);
    }
    let text = get(&format!("https://data.sec.gov/api/xbrl/frames/us-gaap/NetAssetValuePerShare/USD-per-shares/{name}.json")).await?;
    let v: Value = match text {
        Some(t) => serde_json::from_str(&t)?,
        None => Value::Null,
    };
    let _ = std::fs::create_dir_all(dir());
    let _ = std::fs::write(&path, v.to_string());
    Ok((!v.is_null()).then_some(v))
}

/// The filer's NAV per share in a frame, stamped at its period end.
fn nav_point(frame: &Value, cik: u64) -> Option<MetricPoint> {
    let rows = frame["data"].as_array()?;
    let r = rows.iter().find(|r| r["cik"].as_u64() == Some(cik))?;
    let end = NaiveDate::parse_from_str(r["end"].as_str()?, "%Y-%m-%d").ok()?;
    Some(MetricPoint { timestamp: day_ms(end), value: r["val"].as_f64()? })
}

async fn nav(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    if let Some(m) = metric.filter(|m| *m != "nav") {
        bail!("sec: unknown metric '{m}' (supported: nav)");
    }
    let id = cik(symbol).await?;
    let today = chrono::Utc::now().date_naive();
    // Ten years at most; a quarter's NAV is only known some weeks after its end.
    let first = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().date_naive().max(today - chrono::Duration::days(3650)) - chrono::Duration::days(100);
    let mut pts = vec![];
    for (y, q) in quarters(first, today) {
        if let Some(p) = frame(y, q).await?.and_then(|f| nav_point(&f, id)) {
            pts.push(p);
        }
    }
    if pts.is_empty() {
        bail!("sec: {} (CIK {id}) reports no NAV per share since {first}; NAV per share is filed by BDCs and other investment companies", symbol.to_uppercase());
    }
    Ok(pts)
}

#[async_trait]
impl Provider for Sec {
    fn id(&self) -> &'static str {
        "sec"
    }
    fn describe(&self) -> &'static str {
        "SEC XBRL filings: NAV per share of BDCs (listed private credit funds), quarterly"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["nav"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["NAV per share, $, at quarter end; quarterly, 4-6 weeks after quarter end".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(nav(symbol, None, lookback(tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, nav(symbol, None, now_ms() - 200 * DAY_MS).await?, "NAV per share, USD")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(nav(symbol, Some(metric), lookback(tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let items: Vec<(&str, String)> = LIST.iter().map(|(id, name)| (*id, format!("{name}: BDC net asset value (NAV) per share, private credit, quarterly; price to NAV = yahoo:{} / sec:{id}", id.trim_end_matches("#nav")))).collect();
        let refs: Vec<(&str, &str)> = items.iter().map(|(a, b)| (*a, b.as_str())).collect();
        Ok(list_static("sec", &refs, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quarter_ends_and_frame_rows() {
        let d = |y, m, dd| NaiveDate::from_ymd_opt(y, m, dd).unwrap();
        assert_eq!(quarters(d(2026, 2, 10), d(2026, 12, 3)), vec![(2026, 1), (2026, 2), (2026, 3)]);
        assert_eq!(quarters(d(2025, 12, 31), d(2026, 3, 30)), vec![(2025, 4)]);
        let f: Value = serde_json::from_str(r#"{"data":[{"cik":17313,"end":"2026-09-30","val":16.64},{"cik":1287750,"entityName":"ARES CAPITAL CORPORATION","end":"2026-09-30","val":19.31}]}"#).unwrap();
        let p = nav_point(&f, 1287750).unwrap();
        assert_eq!((p.timestamp, p.value), (day_ms(d(2026, 9, 30)), 19.31));
        assert!(nav_point(&f, 1).is_none());
    }
}
