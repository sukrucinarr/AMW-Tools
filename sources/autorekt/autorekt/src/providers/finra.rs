//! FINRA statistics. Reg SHO daily short-sale volume for off-exchange (TRF/ADF/ORF) trades — the
//! public raw material of "dark pool" indicators such as DIX. `finra:SPY` is the daily
//! short-volume ratio (short volume / total off-exchange volume); metrics: `#short_volume_ratio`,
//! `#short_volume`, `#total_volume`. Published each trading day after ~18:00 ET.
//! Consolidated short interest across all venues, twice a month: `finra:KRE#short_interest`
//! (shares sold short at settlement) and `#days_to_cover` (short interest / average daily
//! volume). Customer margin statistics, monthly, $bn: `finra:MARGIN` (= `#debit`, debit balances
//! in margin accounts, "margin debt") and `#free_credit` (free credit in cash and margin accounts).

use super::*;
use crate::http::client;
use chrono::Datelike;
use serde_json::{json, Value};

pub struct Finra;

/// One day's file (cached on disk once the day is complete).
async fn day_file(date: chrono::NaiveDate) -> Result<Option<String>> {
    let ymd = date.format("%Y%m%d").to_string();
    let dir = crate::config::home().join("cache").join("finra");
    let path = dir.join(format!("{ymd}.txt"));
    if let Ok(t) = std::fs::read_to_string(&path) {
        return Ok(Some(t));
    }
    let url = format!("https://cdn.finra.org/equity/regsho/daily/CNMSshvol{ymd}.txt");
    let r = client().get(&url).send().await?;
    if !r.status().is_success() {
        return Ok(None); // weekend, holiday, or not yet published
    }
    let t = r.text().await?;
    if !t.starts_with("Date|") {
        return Ok(None);
    }
    let _ = std::fs::create_dir_all(&dir);
    let _ = std::fs::write(&path, &t);
    Ok(Some(t))
}

fn cache_dir() -> std::path::PathBuf {
    crate::config::home().join("cache").join("finra")
}

fn date(ms: i64) -> String {
    chrono::DateTime::from_timestamp_millis(ms).unwrap_or_default().format("%Y-%m-%d").to_string()
}

/// Short interest rows of one symbol from `start` (at least two years) on; a cached answer
/// covering `start` is reused for half a day.
async fn short_interest(symbol: &str, metric: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let sym = symbol.to_uppercase();
    let path = cache_dir().join(format!("si_{sym}.json"));
    let hit = read_fresh(&path, 12 * 3600).and_then(|b| serde_json::from_slice::<Value>(&b).ok()).filter(|v| v["from"].as_str().is_some_and(|f| f <= date(start).as_str()));
    let rows: Vec<Value> = match hit {
        Some(v) => v["rows"].as_array().cloned().unwrap_or_default(),
        None => {
            let from = date(start.min(now_ms() - 730 * DAY_MS));
            let body = json!({"limit": 5000, "compareFilters": [{"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": sym}], "dateRangeFilters": [{"fieldName": "settlementDate", "startDate": from, "endDate": date(now_ms())}]});
            let r = client().post("https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest").header("Accept", "application/json").json(&body).send().await?;
            if !r.status().is_success() {
                bail!("finra: HTTP {} from the short interest API", r.status().as_u16());
            }
            let text = r.text().await?;
            let rows: Vec<Value> = if text.trim().is_empty() { vec![] } else { serde_json::from_str(&text)? };
            let _ = std::fs::create_dir_all(cache_dir());
            let _ = std::fs::write(&path, serde_json::to_string(&json!({"from": from, "rows": rows}))?);
            rows
        }
    };
    let field = if metric == "days_to_cover" { "daysToCoverQuantity" } else { "currentShortPositionQuantity" };
    let pts: Vec<MetricPoint> = rows
        .iter()
        .filter_map(|r| Some(MetricPoint { timestamp: day_ms(chrono::NaiveDate::parse_from_str(r["settlementDate"].as_str()?, "%Y-%m-%d").ok()?), value: crate::http::num(&r[field])? }))
        .collect();
    if pts.is_empty() {
        bail!("finra: no short interest for '{sym}' since {} (US-listed and OTC symbols)", date(start));
    }
    Ok(pts)
}

const MARGIN_HEAD: [&str; 4] = ["Year-Month", "Debit Balances in Customers' Securities Margin Accounts", "Free Credit Balances in Customers' Cash Accounts", "Free Credit Balances in Customers' Securities Margin Accounts"];

/// Month-end margin statistics in $bn from the sheet's rows ($mn, newest first).
fn parse_margin(rows: &[Vec<String>], metric: &str) -> Result<Vec<MetricPoint>> {
    let head: Vec<&str> = rows.first().map(|r| r.iter().map(|c| c.trim()).collect()).unwrap_or_default();
    if head != MARGIN_HEAD {
        bail!("finra: margin statistics columns are {head:?}, expected {MARGIN_HEAD:?}");
    }
    let mut pts = Vec::new();
    for r in &rows[1..] {
        let cell = |i: usize| r.get(i).and_then(|c| c.trim().parse::<f64>().ok());
        let label = r.first().map_or("", |c| c.trim());
        if label.is_empty() {
            continue;
        }
        let month = chrono::NaiveDate::parse_from_str(&format!("{label}-01"), "%Y-%m-%d").map_err(|_| anyhow::anyhow!("finra: margin statistics month '{label}' is not YYYY-MM"))?;
        let value = match metric {
            "debit" => cell(1),
            _ => cell(2).zip(cell(3)).map(|(a, b)| a + b),
        };
        if let Some(v) = value {
            pts.push(MetricPoint { timestamp: day_ms(month + chrono::Months::new(1) - chrono::Duration::days(1)), value: v / 1000.0 });
        }
    }
    Ok(pts)
}

/// The margin statistics workbook, downloaded at most once a day.
async fn margin(metric: &str) -> Result<Vec<MetricPoint>> {
    if !["debit", "free_credit"].contains(&metric) {
        bail!("finra: unknown metric '{metric}' for MARGIN (supported: debit, free_credit)");
    }
    let path = cache_dir().join("margin-statistics.xlsx");
    let bytes = match read_fresh(&path, 86_400) {
        Some(b) => b,
        None => {
            let r = client().get("https://www.finra.org/sites/default/files/2021-03/margin-statistics.xlsx").send().await?;
            if !r.status().is_success() {
                bail!("finra: HTTP {} for the margin statistics workbook", r.status().as_u16());
            }
            let b = r.bytes().await?.to_vec();
            let _ = std::fs::create_dir_all(cache_dir());
            let _ = std::fs::write(&path, &b);
            b
        }
    };
    parse_margin(&crate::xlsx::sheet(&bytes, None)?.rows, metric)
}

fn is_margin(symbol: &str) -> bool {
    symbol.eq_ignore_ascii_case("MARGIN")
}

async fn rows(symbol: &str, days: usize) -> Result<Vec<(i64, f64, f64)>> {
    let sym = symbol.to_uppercase();
    let mut out = Vec::new();
    let mut d = chrono::Utc::now().date_naive();
    let mut tried = 0;
    // Fetch business days going back until we have `days` files.
    let mut dates = Vec::new();
    while dates.len() < days && tried < days * 2 + 10 {
        tried += 1;
        if d.weekday().number_from_monday() <= 5 {
            dates.push(d);
        }
        d = d.pred_opt().unwrap();
    }
    let files = futures::future::join_all(dates.iter().map(|d| day_file(*d))).await;
    for (date, f) in dates.iter().zip(files) {
        let Ok(Some(text)) = f else { continue };
        let needle = format!("|{sym}|");
        if let Some(line) = text.lines().find(|l| l.contains(&needle)) {
            let p: Vec<&str> = line.split('|').collect();
            if p.len() >= 5 {
                let short: f64 = p[2].parse().unwrap_or(0.0);
                let total: f64 = p[4].parse().unwrap_or(0.0);
                let ts = date.and_hms_opt(0, 0, 0).unwrap().and_utc().timestamp_millis();
                out.push((ts, short, total));
            }
        }
    }
    if out.is_empty() {
        bail!("finra: no short-volume rows for '{sym}' (US-listed symbols only; data starts the evening after each session)");
    }
    out.sort_by_key(|r| r.0);
    Ok(out)
}

#[async_trait]
impl Provider for Finra {
    fn id(&self) -> &'static str {
        "finra"
    }
    fn describe(&self) -> &'static str {
        "FINRA: daily off-exchange (dark pool / TRF) short-sale volume per US stock, short interest, margin debt"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["short_volume_ratio", "short_volume", "total_volume", "short_interest", "days_to_cover", "debit", "free_credit"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let (base, metric) = s.split_once('#').unwrap_or((s, ""));
        vec![match metric {
            _ if is_margin(base) => "month-end balances, about three weeks after month end".into(),
            "short_interest" | "days_to_cover" => "all venues, twice monthly, about eight business days behind".into(),
            _ => "off-exchange only, T+0 evening".into(),
        }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        if is_margin(symbol) {
            return Ok(point_bars(margin("debit").await?, tf, range));
        }
        let pts = self.fetch_metric(symbol, "short_volume_ratio", tf, range).await?;
        Ok(pts.into_iter().map(|p| Bar::point(p.timestamp, p.value)).collect())
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        if is_margin(symbol) {
            return point_ticker(symbol, margin("debit").await?, "");
        }
        let r = rows(symbol, 3).await?;
        let last = r.last().unwrap();
        let prev = r.len().checked_sub(2).map(|i| r[i].1 / r[i].2);
        Ok(Ticker { symbol: symbol.into(), timestamp: last.0, last: last.1 / last.2, open: prev, base_volume: Some(last.2), notes: vec!["short volume ratio".into()], ..Default::default() })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        if is_margin(symbol) {
            return Ok(finish_metric(margin(metric).await?, range));
        }
        if metric == "short_interest" || metric == "days_to_cover" {
            // Two points a month, published with a lag: reach back far enough for `limit` of them.
            let start = range.start.unwrap_or_else(|| range.end_ms() - range.limit as i64 * 16 * DAY_MS - 30 * DAY_MS);
            return Ok(finish_metric(short_interest(symbol, metric, start).await?, range));
        }
        let days = match range.start {
            Some(s) => (((range.end_ms() - s) / 86_400_000) as usize * 5 / 7).max(1) + 1,
            None => range.limit.min(260),
        };
        let r = rows(symbol, days).await?;
        let pts = r
            .into_iter()
            .map(|(t, s, tot)| MetricPoint {
                timestamp: t,
                value: match metric {
                    "short_volume" => s,
                    "total_volume" => tot,
                    _ => if tot > 0.0 { s / tot } else { f64::NAN },
                },
            })
            .collect();
        Ok(finish_metric(pts, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("SPY", "off-exchange (dark pool) short volume ratio, daily, any US stock or ETF ticker"),
            ("KRE#short_interest", "short interest, shares sold short, twice monthly, any US ticker; also #days_to_cover"),
            ("MARGIN", "margin debt: customer debit balances in margin accounts, monthly, $bn"),
            ("MARGIN#free_credit", "free credit balances in customer cash and margin accounts, monthly, $bn"),
        ];
        Ok(list_static("finra", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn margin_rows() {
        let row = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<String>>();
        let rows = vec![row(&MARGIN_HEAD), row(&["2026-10", "1448360", "210290", "212890"]), row(&["1997-01", "103337", "68856"]), vec![]];
        let d = parse_margin(&rows, "debit").unwrap();
        assert_eq!(d.len(), 2);
        assert_eq!(d[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 10, 31).unwrap()));
        assert!((d[0].value - 1448.36).abs() < 1e-9);
        let f = parse_margin(&rows, "free_credit").unwrap();
        assert_eq!(f.len(), 1);
        assert!((f[0].value - 423.18).abs() < 1e-9);
        assert!(parse_margin(&[row(&["Month", "Debit"])], "debit").is_err());
    }
}
