//! FINRA TRACE corporate bond trades (public, as reported). `trace:21873SAK4` (a CUSIP) gives
//! bars built from trades at any interval: OHLC of reported prices (per 100 par) and volume as
//! par traded in $mm, where capped prints (`1MM+` high yield, `5MM+` investment grade) count at
//! the cap. Metrics per bar: `#yield` (par-weighted yield to worst, %), `#volume` (par, $mm) and
//! `#trades`. Cancelled trades, and the reports that corrections replace, are removed.
//! `autorekt search <issuer>` lists an issuer's bonds. Trades are cached per CUSIP: completed
//! days are kept, the latest two days are fetched again; history covers three years.

use super::*;
use crate::http::{client, num};
use chrono::{Duration, NaiveDate, TimeZone};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap};

pub struct Trace;

const BASE: &str = "https://services-dynarep.ddwa.finra.org/public/reporting/v2/data/group/FixedIncomeMarket/name";
const TRADE_FIELDS: &[&str] = &["tradeExecutionDate", "tradeExecutionTime", "reportedTradeVolume", "lastSalePrice", "lastSaleYield", "reportingPartySideCode", "contraPartyTypeCode", "tradeStatus"];
const INFO_FIELDS: &[&str] = &["cusip", "issuerName", "couponRate", "maturityDate", "traceGradeCode"];

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
struct Trade {
    date: NaiveDate,
    /// HH:MM:SS, US Eastern.
    time: String,
    price: f64,
    yld: Option<f64>,
    /// Par in $mm; for a capped print, the cap.
    par: f64,
    capped: bool,
}

#[derive(Serialize, Deserialize, Default)]
struct Cache {
    /// Earliest date whose trades are all here.
    from: Option<NaiveDate>,
    /// Last date treated as complete; later days are fetched again.
    final_until: Option<NaiveDate>,
    trades: Vec<Trade>,
}

fn dir() -> std::path::PathBuf {
    crate::config::home().join("cache").join("trace")
}

fn eastern() -> chrono_tz::Tz {
    chrono_tz::America::New_York
}

fn today() -> NaiveDate {
    chrono::Utc::now().with_timezone(&eastern()).date_naive()
}

fn utc_ms(t: &Trade) -> i64 {
    let dt = chrono::NaiveTime::parse_from_str(&t.time, "%H:%M:%S").map(|tm| t.date.and_time(tm)).unwrap_or_else(|_| t.date.and_hms_opt(0, 0, 0).unwrap());
    eastern().from_local_datetime(&dt).earliest().map_or_else(|| dt.and_utc().timestamp_millis(), |d| d.timestamp_millis())
}

fn cusip(symbol: &str) -> Result<String> {
    let s = symbol.to_uppercase();
    if s.len() != 9 || !s.chars().all(|c| c.is_ascii_alphanumeric()) {
        bail!("trace: '{symbol}' is not a CUSIP (9 characters, e.g. 21873SAK4); find bonds with `autorekt search <issuer>`");
    }
    Ok(s)
}

/// One request to a FINRA fixed income dataset: the rows and the total number matching.
async fn query(dataset: &str, body: &Value) -> Result<(Vec<Value>, usize)> {
    let r = client().post(format!("{BASE}/{dataset}")).header("Cookie", "XSRF-TOKEN=x").header("X-XSRF-TOKEN", "x").header("Accept", "application/json").json(body).send().await?;
    let status = r.status().as_u16();
    if status != 200 {
        bail!("trace: HTTP {status} from FINRA {dataset}");
    }
    let v: Value = r.json().await?;
    if v["status"] != "success" {
        bail!("trace: FINRA {dataset} answered {}", v["statusMessage"].as_str().unwrap_or("an error"));
    }
    let total = v["returnBody"]["headers"]["Record-Total"][0].as_str().and_then(|s| s.parse().ok()).unwrap_or(0);
    let data = v["returnBody"]["data"].as_str().ok_or_else(|| anyhow::anyhow!("trace: FINRA {dataset} returned no data field"))?;
    Ok((serde_json::from_str(data)?, total))
}

fn trade(r: &Value) -> Result<Trade> {
    let s = |k: &str| r[k].as_str().unwrap_or("");
    let (par, capped) = match s("reportedTradeVolume") {
        "1MM+" => (1.0, true),
        "5MM+" => (5.0, true),
        v => (v.parse::<f64>().map_err(|_| anyhow::anyhow!("trace: unexpected trade size '{v}'"))? / 1e6, false),
    };
    Ok(Trade {
        date: NaiveDate::parse_from_str(s("tradeExecutionDate"), "%Y-%m-%d")?,
        time: s("tradeExecutionTime").to_string(),
        price: num(&r["lastSalePrice"]).ok_or_else(|| anyhow::anyhow!("trace: trade without a price on {}", s("tradeExecutionDate")))?,
        yld: num(&r["lastSaleYield"]),
        par,
        capped,
    })
}

/// Trades that stand: status M is a trade report, N cancels an earlier report and O corrects one.
/// Each N or O removes the M report with the same execution time, side and contra party
/// (preferring the same price and size); N reports themselves are dropped.
fn clean(rows: &[Value]) -> Result<Vec<Trade>> {
    let s = |r: &Value, k: &str| r[k].as_str().unwrap_or("").to_string();
    let key = |r: &Value| [s(r, "tradeExecutionDate"), s(r, "tradeExecutionTime"), s(r, "reportingPartySideCode"), s(r, "contraPartyTypeCode")];
    let mut reports: HashMap<[String; 4], Vec<usize>> = HashMap::new();
    for (i, r) in rows.iter().enumerate() {
        match r["tradeStatus"].as_str() {
            Some("M") => reports.entry(key(r)).or_default().push(i),
            Some("N" | "O") => {}
            other => bail!("trace: unknown trade status {other:?}"),
        }
    }
    let mut keep = vec![true; rows.len()];
    for (i, r) in rows.iter().enumerate().filter(|(_, r)| r["tradeStatus"] != "M") {
        keep[i] = r["tradeStatus"] == "O";
        let Some(c) = reports.get_mut(&key(r)) else { continue };
        let score = |j: usize| (rows[j]["lastSalePrice"] == r["lastSalePrice"]) as u8 + (rows[j]["reportedTradeVolume"] == r["reportedTradeVolume"]) as u8;
        if let Some(k) = (0..c.len()).rev().max_by_key(|&k| score(c[k])) {
            keep[c.remove(k)] = false;
        }
    }
    rows.iter().zip(keep).filter(|(_, k)| *k).map(|(r, _)| trade(r)).collect()
}

async fn fetch(cusip: &str, a: NaiveDate, b: NaiveDate) -> Result<Vec<Trade>> {
    let mut rows: Vec<Value> = vec![];
    loop {
        let body = json!({
            "fields": TRADE_FIELDS,
            "compareFilters": [{"fieldName": "cusip", "fieldValue": cusip, "compareType": "EQUAL"}],
            "dateRangeFilters": [{"fieldName": "tradeExecutionDate", "startDate": a.to_string(), "endDate": b.to_string()}],
            "sortFields": ["tradeExecutionDate", "tradeExecutionTime"],
            "limit": 5000,
            "offset": rows.len(),
        });
        let (page, total) = query("CorporateAndAgencyTradeHistory", &body).await?;
        let n = page.len();
        rows.extend(page);
        if n == 0 || rows.len() >= total {
            break;
        }
    }
    clean(&rows)
}

/// Trades from `start` on, ascending.
async fn trades(cusip: &str, start: NaiveDate) -> Result<Vec<Trade>> {
    let today = today();
    let start = start.max(today - chrono::Months::new(36)).min(today);
    let path = dir().join(format!("{cusip}.json"));
    let mut c: Cache = std::fs::read(&path).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default();
    let just_written = read_fresh(&path, 300).is_some();
    let mut spans = vec![];
    match c.from {
        None => spans.push((start, today)),
        Some(f) if start < f => spans.push((start, f.pred_opt().unwrap())),
        _ => {}
    }
    let refresh = c.final_until.filter(|f| *f < today && !just_written);
    if let Some(f) = refresh {
        spans.push((f.succ_opt().unwrap(), today));
    }
    if spans.is_empty() {
        return Ok(c.trades);
    }
    for (a, b) in spans {
        let new = fetch(cusip, a, b).await?;
        c.trades.retain(|t| t.date < a || t.date > b);
        c.trades.extend(new);
    }
    c.trades.sort_by(|x, y| (x.date, &x.time).cmp(&(y.date, &y.time)));
    c.from = Some(c.from.map_or(start, |f| f.min(start)));
    if c.final_until.is_none() || refresh.is_some() {
        c.final_until = Some(today - Duration::days(2));
    }
    let _ = std::fs::create_dir_all(dir());
    let _ = std::fs::write(&path, serde_json::to_string(&c)?);
    Ok(c.trades)
}

/// Bar time of a trade: its trade date for daily and longer bars, else its execution time.
fn stamp(t: &Trade, tf: Timeframe) -> i64 {
    bucket_start(if tf.secs >= 86_400 { day_ms(t.date) } else { utc_ms(t) }, tf)
}

fn bars(trades: &[Trade], tf: Timeframe) -> Vec<Bar> {
    let mut out: Vec<Bar> = vec![];
    for t in trades {
        let ts = stamp(t, tf);
        match out.last_mut() {
            Some(b) if b.timestamp == ts => {
                b.high = b.high.max(t.price);
                b.low = b.low.min(t.price);
                b.close = t.price;
                b.volume += t.par;
            }
            _ => out.push(Bar { timestamp: ts, open: t.price, high: t.price, low: t.price, close: t.price, volume: t.par, closed: true }),
        }
    }
    out
}

fn metric(trades: &[Trade], tf: Timeframe, m: &str) -> Result<Vec<MetricPoint>> {
    // bar time -> (par, par with a yield, yield x par, trades)
    let mut acc: BTreeMap<i64, (f64, f64, f64, usize)> = BTreeMap::new();
    for t in trades {
        let a = acc.entry(stamp(t, tf)).or_default();
        a.0 += t.par;
        if let Some(y) = t.yld {
            a.1 += t.par;
            a.2 += y * t.par;
        }
        a.3 += 1;
    }
    let value = |a: &(f64, f64, f64, usize)| -> Result<Option<f64>> {
        Ok(match m {
            "yield" => (a.1 > 0.0).then(|| a.2 / a.1),
            "volume" => Some(a.0),
            "trades" => Some(a.3 as f64),
            _ => bail!("trace: unknown metric '{m}' (supported: yield, volume, trades)"),
        })
    };
    let mut out = vec![];
    for (timestamp, a) in &acc {
        if let Some(value) = value(a)? {
            out.push(MetricPoint { timestamp: *timestamp, value });
        }
    }
    Ok(out)
}

/// Start date of a request: `limit` bars back, and at least a month since bonds trade sparsely.
fn start_date(tf: Timeframe, range: Range) -> NaiveDate {
    let ms = range.start.unwrap_or_else(|| range.end_ms() - (tf.ms() * range.limit as i64 * 3 / 2).max(30 * DAY_MS));
    chrono::DateTime::from_timestamp_millis(ms).unwrap_or_default().date_naive()
}

fn grade(code: &str) -> String {
    match code {
        "H" => "high yield (HY)".into(),
        "I" => "investment grade (IG)".into(),
        c => format!("TRACE grade {c}"),
    }
}

/// "COREWEAVE INC 9.625% 2032-07-15, high yield (HY)"
fn describe(r: &Value) -> String {
    let s = |k: &str| r[k].as_str().unwrap_or("");
    let coupon = num(&r["couponRate"]).map(|c| format!("{c}%")).unwrap_or_default();
    format!("{} {coupon} {}, {}", s("issuerName"), s("maturityDate"), grade(s("traceGradeCode")))
}

fn info_path(cusip: &str) -> std::path::PathBuf {
    dir().join(format!("{cusip}.info.json"))
}

/// Issuer, coupon, maturity and grade of a bond, cached for a week.
async fn info(cusip: &str) -> Result<Value> {
    let path = info_path(cusip);
    if let Some(v) = read_fresh(&path, 7 * 86_400).and_then(|b| serde_json::from_slice(&b).ok()) {
        return Ok(v);
    }
    let body = json!({"fields": INFO_FIELDS, "orFilters": [{"compareFilters": [{"fieldName": "cusip", "fieldValue": cusip, "compareType": "EQUAL"}]}], "limit": 1, "offset": 0});
    let (rows, _) = query("CorporateAndAgencySecurities", &body).await?;
    let v = rows.into_iter().next().ok_or_else(|| anyhow::anyhow!("trace: FINRA has no corporate or agency bond with CUSIP {cusip}"))?;
    let _ = std::fs::create_dir_all(dir());
    let _ = std::fs::write(&path, v.to_string());
    Ok(v)
}

#[async_trait]
impl Provider for Trace {
    fn id(&self) -> &'static str {
        "trace"
    }
    fn describe(&self) -> &'static str {
        "FINRA TRACE corporate bond trades by CUSIP: price bars, yield, par volume, trade count"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["yield", "volume", "trades"]
    }
    fn notes(&self, symbol: &str) -> Vec<String> {
        let mut v: Vec<String> = std::fs::read(info_path(&symbol.split('#').next().unwrap_or(symbol).to_uppercase())).ok().and_then(|b| serde_json::from_slice::<Value>(&b).ok()).map(|i| describe(&i)).into_iter().collect();
        v.push("TRACE trades; price per 100 par, volume par $mm (1MM+/5MM+ prints at the cap)".into());
        v
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        let c = cusip(symbol)?;
        Ok(finish(bars(&trades(&c, start_date(tf, range)).await?, tf), range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let c = cusip(symbol)?;
        let (_, trades) = tokio::try_join!(info(&c), trades(&c, today() - Duration::days(30)))?;
        let last = trades.last().ok_or_else(|| anyhow::anyhow!("trace: no trades in {c} in the last 30 days"))?;
        let day: Vec<&Trade> = trades.iter().filter(|t| t.date == last.date).collect();
        let par: f64 = day.iter().map(|t| t.par).sum();
        let plus = |capped: bool| if capped { "+" } else { "" };
        let mut notes: Vec<String> = last.yld.map(|y| format!("last yield {y:.2}%")).into_iter().collect();
        notes.push(format!("last trade {} ET, ${}mm{} par", last.time.get(..5).unwrap_or(""), last.par, plus(last.capped)));
        let when = if last.date == today() { "today".to_string() } else { format!("on {}", last.date) };
        notes.push(format!("{} trades {when}, ${par:.1}mm{} par", day.len(), plus(day.iter().any(|t| t.capped))));
        Ok(Ticker {
            symbol: symbol.into(),
            timestamp: utc_ms(last),
            last: last.price,
            open: trades.iter().rev().find(|t| t.date < last.date).map(|t| t.price),
            high: day.iter().map(|t| t.price).reduce(f64::max),
            low: day.iter().map(|t| t.price).reduce(f64::min),
            base_volume: Some(par),
            notes,
            ..Default::default()
        })
    }
    async fn fetch_metric(&self, symbol: &str, m: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        let c = cusip(symbol)?;
        Ok(finish_metric(metric(&trades(&c, start_date(tf, range)).await?, tf, m)?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let Some(q) = filter.map(str::trim).filter(|q| q.len() >= 3) else { return Ok(vec![]) };
        let name: String = q.to_lowercase().chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect();
        let path = dir().join(format!("search_{name}.json"));
        let mut rows: Vec<Value> = match read_fresh(&path, 86_400).and_then(|b| serde_json::from_slice(&b).ok()) {
            Some(v) => v,
            None => {
                let fields = json!([{"name": "issuerName", "boost": 1}, {"name": "cusip", "boost": 1}, {"name": "issueSymbolIdentifier", "boost": 1}]);
                let body = json!({"fields": INFO_FIELDS, "multiFieldMatchFilters": [{"searchValue": q, "fuzzy": false, "synonym": true, "fields": fields}], "limit": 200, "offset": 0});
                let (rows, _) = query("CorporateAndAgencySecurities", &body).await?;
                let _ = std::fs::create_dir_all(dir());
                let _ = std::fs::write(&path, serde_json::to_string(&rows)?);
                rows
            }
        };
        let today = today().to_string();
        rows.retain(|r| r["maturityDate"].as_str().is_some_and(|m| m >= today.as_str()));
        rows.sort_by(|a, b| a["maturityDate"].as_str().cmp(&b["maturityDate"].as_str()));
        Ok(rows
            .iter()
            .filter_map(|r| Some(MarketInfo { id: format!("trace:{}", r["cusip"].as_str()?), kind: "bond".into(), note: Some(format!("corporate bond, {}; TRACE trades, #yield #volume #trades", describe(r))) }))
            .collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn row(time: &str, vol: &str, price: &str, status: &str) -> Value {
        json!({"tradeExecutionDate": "2026-11-18", "tradeExecutionTime": time, "reportedTradeVolume": vol, "lastSalePrice": price, "lastSaleYield": "15.0", "reportingPartySideCode": "S", "contraPartyTypeCode": "D", "tradeStatus": status})
    }

    #[test]
    fn cancels_and_corrections_replace_reports() {
        let rows = vec![
            row("10:00:00", "1MM+", "79.5", "M"),
            row("10:00:00", "1MM+", "79.5", "M"),
            row("10:00:00", "1MM+", "79.5", "N"),
            row("11:00:00", "1000000.00", "97.125", "M"),
            row("11:00:00", "1000000.00", "87.125", "O"),
            row("12:00:00", "250000.00", "80", "M"),
        ];
        let t = clean(&rows).unwrap();
        let got: Vec<(&str, f64, f64, bool)> = t.iter().map(|t| (t.time.as_str(), t.price, t.par, t.capped)).collect();
        assert_eq!(got, vec![("10:00:00", 79.5, 1.0, true), ("11:00:00", 87.125, 1.0, false), ("12:00:00", 80.0, 0.25, false)]);
        assert!(clean(&[row("10:00:00", "1MM+", "79.5", "X")]).is_err());
    }

    #[test]
    fn bars_and_weighted_yield() {
        let tr = |time: &str, price: f64, yld: f64, par: f64| Trade { date: NaiveDate::from_ymd_opt(2026, 12, 3).unwrap(), time: time.into(), price, yld: Some(yld), par, capped: false };
        let t = vec![tr("09:30:00", 78.0, 15.4, 1.0), tr("09:30:40", 78.5, 15.2, 3.0), tr("14:00:00", 77.0, 15.8, 0.5)];
        let b = bars(&t, Timeframe::D1);
        assert_eq!(b.len(), 1);
        assert_eq!((b[0].open, b[0].high, b[0].low, b[0].close, b[0].volume), (78.0, 78.5, 77.0, 77.0, 4.5));
        assert_eq!(bars(&t, Timeframe::M1).len(), 2);
        assert_eq!(bars(&t, Timeframe::M1)[0].timestamp, chrono::DateTime::parse_from_rfc3339("2026-12-03T14:30:00Z").unwrap().timestamp_millis());
        let y = metric(&t, Timeframe::D1, "yield").unwrap();
        assert!((y[0].value - (15.4 + 15.2 * 3.0 + 15.8 * 0.5) / 4.5).abs() < 1e-12);
        assert_eq!(metric(&t, Timeframe::D1, "trades").unwrap()[0].value, 3.0);
    }
}
