//! Eris SOFR swap futures end-of-day files (public directory, one business day behind).
//! `eris:SOFR10Y` (also SOFR1M 3M 6M 12M 18M 2Y-10Y 12Y 15Y 20Y 25Y 30Y 40Y 50Y) is the par
//! coupon curve: the fixed rate of a spot-starting SOFR swap, in percent, daily since October
//! 2020. Forward-starting swap futures by contract code, e.g. `eris:YIYH27` (10y starting in
//! March 2027): the contract's fair coupon in percent, from each day's settlement file, for the
//! last month only. Codes: YI + tenor letter (A 1y, T 2y, C 3y, D 4y, W 5y, B 7y, Y 10y, I 12y,
//! L 15y, O 20y, E 30y) + IMM month (H M U Z) + year.

use super::*;
use crate::http::client;
use chrono::{Datelike, Duration, NaiveDate};
use std::collections::BTreeMap;

pub struct Eris;

const BASE: &str = "https://files.erisfutures.com/ftp";
const PAR: &[&str] = &[
    "SOFR1W", "SOFR1M", "SOFR3M", "SOFR6M", "SOFR9M", "SOFR12M", "SOFR18M", "SOFR2Y", "SOFR3Y", "SOFR4Y", "SOFR5Y", "SOFR6Y", "SOFR7Y", "SOFR8Y", "SOFR9Y", "SOFR10Y",
    "SOFR12Y", "SOFR15Y", "SOFR20Y", "SOFR25Y", "SOFR30Y", "SOFR40Y", "SOFR50Y",
];
const TENORS: &[(char, &str)] = &[('A', "1y"), ('T', "2y"), ('C', "3y"), ('D', "4y"), ('W', "5y"), ('B', "7y"), ('Y', "10y"), ('I', "12y"), ('L', "15y"), ('O', "20y"), ('E', "30y")];
/// The historical file is fetched again once it is this far behind; daily files fill the gap.
const HISTORY_LAG_DAYS: i64 = 14;
/// Forward-starting contracts are read from one settlement file per day, so only this far back.
const FORWARD_DAYS: i64 = 31;

/// Column (tenor or contract) → rate in percent.
type Curve = BTreeMap<String, f64>;

/// A file from the public directory; None when it does not exist (holiday, not yet published).
async fn file(name: &str) -> Result<Option<String>> {
    let url = format!("{BASE}/{name}");
    let r = client().get(&url).send().await?;
    match r.status().as_u16() {
        404 => Ok(None),
        s if (200..300).contains(&s) => Ok(Some(r.text().await?)),
        s => bail!("eris: HTTP {s} for {url}"),
    }
}

fn col(h: &csv::StringRecord, name: &str) -> Result<usize> {
    h.iter().position(|c| c == name).ok_or_else(|| anyhow::anyhow!("eris: column '{name}' missing"))
}

/// `Eris_Historical_ParCouponCurve_SOFR.csv`: one row per day, one column per tenor.
fn parse_history(text: &str) -> Result<BTreeMap<NaiveDate, Curve>> {
    let mut rd = csv::ReaderBuilder::new().flexible(true).from_reader(text.as_bytes());
    let h = rd.headers()?.clone();
    if h.get(0) != Some("Evaluation Date") {
        bail!("eris: unexpected header in the historical par curve file");
    }
    let mut out = BTreeMap::new();
    for r in rd.records() {
        let r = r?;
        // Rows from October 2020 hold fewer tenors than the header names, without saying which.
        if r.len() != h.len() {
            continue;
        }
        let d = NaiveDate::parse_from_str(&r[0], "%Y-%m-%d")?;
        out.insert(d, h.iter().zip(r.iter()).skip(1).filter_map(|(k, v)| Some((k.to_string(), v.parse().ok()?))).collect());
    }
    Ok(out)
}

/// A daily file with one row per symbol: the fair coupon of each row passing `keep`.
fn parse_rows(text: &str, keep: impl Fn(&csv::StringRecord, &csv::StringRecord) -> bool) -> Result<Curve> {
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let h = rd.headers()?.clone();
    let (sym, fair) = (col(&h, "Symbol")?, col(&h, "FairCoupon (%)")?);
    let mut out = Curve::new();
    for r in rd.records() {
        let r = r?;
        if keep(&h, &r) {
            out.insert(r[sym].to_string(), r[fair].parse().map_err(|_| anyhow::anyhow!("eris: unreadable fair coupon for {}", &r[sym]))?);
        }
    }
    Ok(out)
}

/// Contracts that start after the evaluation date.
fn forward_starting(h: &csv::StringRecord, r: &csv::StringRecord) -> bool {
    let date = |name: &str| col(h, name).ok().and_then(|i| NaiveDate::parse_from_str(&r[i], "%m/%d/%Y").ok());
    matches!((date("EvaluationDate"), date("EffectiveDate")), (Some(ev), Some(eff)) if eff > ev)
}

async fn history() -> Result<BTreeMap<NaiveDate, Curve>> {
    static LOCK: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());
    let _guard = LOCK.lock().await;
    let dir = crate::config::home().join("cache").join("eris");
    let path = dir.join("historical_par_sofr.csv");
    let today = chrono::Utc::now().date_naive();
    if let Ok(text) = std::fs::read_to_string(&path) {
        let h = parse_history(&text)?;
        let age = std::fs::metadata(&path)?.modified()?.elapsed().unwrap_or_default();
        let behind = h.keys().last().is_none_or(|d| *d < today - Duration::days(HISTORY_LAG_DAYS));
        if !behind || age < std::time::Duration::from_secs(86_400) {
            return Ok(h);
        }
    }
    let text = file("Eris_Historical_ParCouponCurve_SOFR.csv").await?.ok_or_else(|| anyhow::anyhow!("eris: historical par curve file not found"))?;
    let h = parse_history(&text)?;
    std::fs::create_dir_all(&dir)?;
    std::fs::write(&path, &text)?;
    Ok(h)
}

async fn par_day(d: NaiveDate) -> Result<BTreeMap<NaiveDate, Curve>> {
    let name = format!("Eris_{}_EOD_ParCouponCurve_SOFR.csv", d.format("%Y%m%d"));
    Ok(match file(&name).await? {
        Some(t) => BTreeMap::from([(d, parse_rows(&t, |_, _| true)?)]),
        None => BTreeMap::new(),
    })
}

async fn settles_day(d: NaiveDate) -> Result<BTreeMap<NaiveDate, Curve>> {
    let name = format!("Eris_Instruments_{}_Settles.csv", d.format("%Y%m%d"));
    Ok(match file(&name).await? {
        Some(t) => BTreeMap::from([(d, parse_rows(&t, forward_starting)?)]),
        None => BTreeMap::new(),
    })
}

fn is_contract(s: &str) -> bool {
    let b = s.as_bytes();
    s.len() == 6 && s.starts_with("YI") && TENORS.iter().any(|(c, _)| *c as u8 == b[2]) && b"HMUZ".contains(&b[3]) && s[4..].chars().all(|c| c.is_ascii_digit())
}

async fn series(symbol: &str, start: i64, end: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let (first, last) = days::span(start, end);
    let curves = if PAR.contains(&s.as_str()) {
        let mut h = history().await?;
        if let Some(after) = h.keys().last().map(|d| *d + Duration::days(1)).filter(|a| *a <= last) {
            h.extend(days::cached("eris/par", after.max(first), last, 1, |a, _| par_day(a)).await?);
        }
        h
    } else if is_contract(&s) {
        let from = first.max(chrono::Utc::now().date_naive() - Duration::days(FORWARD_DAYS));
        days::cached("eris/settles", from, last, 1, |a, _| settles_day(a)).await?
    } else {
        bail!("eris: unknown series '{symbol}' (par curve SOFR1M ... SOFR10Y ... SOFR50Y, or a forward-starting contract such as YIYH27)");
    };
    let pts: Vec<MetricPoint> = curves.range(first..=last).filter_map(|(d, c)| Some(MetricPoint { timestamp: day_ms(*d), value: *c.get(&s)? })).collect();
    if pts.is_empty() {
        bail!("eris: no {s} values between {first} and {last}");
    }
    Ok(pts)
}

/// Third Wednesday of a month: when Eris quarterly contracts start.
fn imm(y: i32, m: u32) -> NaiveDate {
    let first = NaiveDate::from_ymd_opt(y, m, 1).unwrap();
    first + Duration::days((9 - first.weekday().num_days_from_monday() as i64) % 7 + 14)
}

/// The next `n` quarterly start dates after `today`, with their contract month codes.
fn next_quarters(today: NaiveDate, n: usize) -> Vec<(NaiveDate, String)> {
    let mut out = Vec::new();
    let (mut y, mut m) = (today.year(), (today.month() + 2) / 3 * 3);
    while out.len() < n {
        let d = imm(y, m);
        if d > today {
            out.push((d, format!("{}{:02}", ['H', 'M', 'U', 'Z'][(m / 3 - 1) as usize], y % 100)));
        }
        (y, m) = if m == 12 { (y + 1, 3) } else { (y, m + 3) };
    }
    out
}

#[async_trait]
impl Provider for Eris {
    fn id(&self) -> &'static str {
        "eris"
    }
    fn describe(&self) -> &'static str {
        "Eris SOFR swap futures: daily SOFR par coupon curve (spot-starting swap rates) and forward-starting contracts' fair coupons"
    }
    fn notes(&self, symbol: &str) -> Vec<String> {
        if is_contract(&symbol.to_uppercase()) {
            vec!["forward-starting fair coupon at settlement, previous business day; last month only".into()]
        } else {
            vec!["par coupon at settlement, previous business day".into()]
        }
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, lookback(tf, range), range.end_ms()).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, now_ms() - 10 * DAY_MS, now_ms()).await?, "%")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let mut items: Vec<(String, String)> = ["1M", "3M", "6M", "12M", "2Y", "3Y", "5Y", "7Y", "10Y", "15Y", "20Y", "30Y"]
            .iter()
            .map(|t| (format!("SOFR{t}"), format!("SOFR par swap rate {} (Eris swap futures settlement curve), %", t.to_lowercase())))
            .collect();
        for (d, code) in next_quarters(chrono::Utc::now().date_naive(), 2) {
            for (c, tenor) in TENORS.iter().filter(|(c, _)| "TWYE".contains(*c)) {
                items.push((format!("YI{c}{code}"), format!("forward-starting SOFR swap {tenor} from {d} (Eris swap future), fair coupon %")));
            }
        }
        let refs: Vec<(&str, &str)> = items.iter().map(|(a, b)| (a.as_str(), b.as_str())).collect();
        Ok(list_static("eris", &refs, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_the_historical_curve() {
        let text = "Evaluation Date,SOFR1W,SOFR10Y\n2026-12-02,4.0272361645,4.711753807\n2020-10-15,0.07\n";
        let h = parse_history(text).unwrap();
        assert_eq!(h.len(), 1);
        assert_eq!(h[&NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()]["SOFR10Y"], 4.711753807);
    }

    #[test]
    fn keeps_forward_starting_contracts() {
        let text = "Symbol,EvaluationDate,EffectiveDate,FairCoupon (%)\nYIYZ20,12/02/2026,12/16/2020,4.65\nYIYH27,12/02/2026,03/17/2027,4.7315\n";
        let c = parse_rows(text, forward_starting).unwrap();
        assert_eq!(c.len(), 1);
        assert_eq!(c["YIYH27"], 4.7315);
    }

    #[test]
    fn quarterly_codes() {
        assert_eq!(imm(2026, 12), NaiveDate::from_ymd_opt(2026, 12, 16).unwrap());
        assert_eq!(imm(2027, 3), NaiveDate::from_ymd_opt(2027, 3, 17).unwrap());
        let q = next_quarters(NaiveDate::from_ymd_opt(2026, 12, 3).unwrap(), 2);
        assert_eq!(q.iter().map(|x| x.1.as_str()).collect::<Vec<_>>(), ["Z26", "H27"]);
        assert!(is_contract("YIYH27") && !is_contract("YIXH27") && !is_contract("SOFR10Y"));
    }
}
