//! Bank of England UK OIS (SONIA) curve, fitted daily from market quotes and published the next
//! morning, since 2009. Spot rates `boe:OIS2Y` (also OIS1Y OIS5Y OIS10Y) are zero-coupon rates,
//! continuously compounded, in percent. Forward rates: `boe:FWD1Y1Y` and `boe:FWD5Y5Y` (the
//! average of the curve's forward rates over that span, from the spot rates), and the
//! instantaneous forward of the short end `boe:FWD1M` (also FWD3M FWD6M FWD12M), which reads the
//! expected SONIA that many months ahead. The current month comes from the latest file, earlier
//! days from the archive, both kept on disk.

use super::*;
use crate::http::client;
use chrono::{Datelike, Duration, NaiveDate};
use std::collections::BTreeMap;
use std::io::Read;

pub struct Boe;

const BASE: &str = "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves";
const LIST: &[(&str, &str)] = &[
    ("OIS1Y", "UK OIS (SONIA) spot rate 1y, Bank of England curve, zero-coupon continuously compounded %"),
    ("OIS2Y", "UK OIS (SONIA) spot rate 2y, Bank of England curve, %"),
    ("OIS5Y", "UK OIS (SONIA) spot rate 5y, Bank of England curve, %"),
    ("OIS10Y", "UK OIS (SONIA) spot rate 10y, Bank of England curve, %"),
    ("FWD1Y1Y", "UK OIS (SONIA) forward rate 1y in 1y, Bank of England curve, %"),
    ("FWD5Y5Y", "UK OIS (SONIA) forward rate 5y in 5y, Bank of England curve, %"),
    ("FWD1M", "UK OIS (SONIA) instantaneous forward 1 month ahead: expected SONIA, Bank of England curve, %"),
    ("FWD3M", "UK OIS (SONIA) instantaneous forward 3 months ahead, %"),
    ("FWD6M", "UK OIS (SONIA) instantaneous forward 6 months ahead, %"),
    ("FWD12M", "UK OIS (SONIA) instantaneous forward 12 months ahead, %"),
];
/// Spot years and short-end forward months kept from the curves.
const SPOT_YEARS: &[u32] = &[1, 2, 5, 10];
const FWD_MONTHS: &[u32] = &[1, 3, 6, 12];

/// Kept values by day: OIS<n>Y and FWD<n>M.
type Days = BTreeMap<NaiveDate, BTreeMap<String, f64>>;

/// The XML of a zip entry.
fn entry<R: std::io::Read + std::io::Seek>(z: &mut zip::ZipArchive<R>, name: &str) -> Result<String> {
    let mut s = String::new();
    z.by_name(name)?.read_to_string(&mut s)?;
    Ok(s)
}

fn texts(n: roxmltree::Node) -> String {
    n.descendants().filter(|d| d.has_tag_name("t")).filter_map(|d| d.text()).collect()
}

/// Rows of a worksheet as (column letters, value) cells, shared strings resolved.
fn rows(xml: &str, shared: &[String]) -> Result<Vec<Vec<(String, String)>>> {
    let doc = roxmltree::Document::parse(xml)?;
    Ok(doc
        .descendants()
        .filter(|n| n.has_tag_name("row"))
        .map(|row| {
            row.children()
                .filter(|c| c.has_tag_name("c"))
                .filter_map(|c| {
                    let v = c.children().find(|x| x.has_tag_name("v"))?.text()?;
                    let v = match c.attribute("t") {
                        Some("s") => shared.get(v.parse::<usize>().ok()?)?.clone(),
                        Some("e") => return None,
                        _ => v.to_string(),
                    };
                    Some((c.attribute("r")?.trim_end_matches(|ch: char| ch.is_ascii_digit()).to_string(), v))
                })
                .collect()
        })
        .collect())
}

/// One sheet's values by day and by maturity in years, read under its "years:" header row.
fn sheet(rows: &[Vec<(String, String)>]) -> Result<BTreeMap<NaiveDate, Vec<(f64, f64)>>> {
    let head = rows.iter().find(|r| r.first().is_some_and(|(c, v)| c == "A" && v.trim() == "years:")).ok_or_else(|| anyhow::anyhow!("boe: no 'years:' header row"))?;
    let years: BTreeMap<&str, f64> = head.iter().skip(1).filter_map(|(c, v)| Some((c.as_str(), v.parse().ok()?))).collect();
    let epoch = NaiveDate::from_ymd_opt(1899, 12, 30).unwrap();
    let mut out = BTreeMap::new();
    for r in rows {
        let Some(serial) = r.first().filter(|(c, _)| c == "A").and_then(|(_, v)| v.parse::<f64>().ok()) else { continue };
        let vals: Vec<(f64, f64)> = r.iter().skip(1).filter_map(|(c, v)| Some((*years.get(c.as_str())?, v.parse().ok()?))).collect();
        if !vals.is_empty() {
            out.insert(epoch + Duration::days(serial as i64), vals);
        }
    }
    Ok(out)
}

/// The kept values of one workbook: its spot curve and short-end forward sheets.
fn workbook(bytes: &[u8]) -> Result<Days> {
    let mut z = zip::ZipArchive::new(std::io::Cursor::new(bytes))?;
    let book = entry(&mut z, "xl/workbook.xml")?;
    let rels = entry(&mut z, "xl/_rels/workbook.xml.rels")?;
    let shared: Vec<String> = match entry(&mut z, "xl/sharedStrings.xml") {
        Ok(x) => roxmltree::Document::parse(&x)?.descendants().filter(|n| n.has_tag_name("si")).map(texts).collect(),
        Err(_) => vec![],
    };
    let (book, rels) = (roxmltree::Document::parse(&book)?, roxmltree::Document::parse(&rels)?);
    let path = |suffix: &str| -> Option<String> {
        let s = book.descendants().find(|n| n.has_tag_name("sheet") && n.attribute("name").is_some_and(|x| x.ends_with(suffix)))?;
        let id = s.attributes().find(|a| a.name() == "id")?.value();
        let target = rels.descendants().find(|n| n.attribute("Id") == Some(id))?.attribute("Target")?;
        Some(format!("xl/{}", target.trim_start_matches("/xl/")))
    };
    let mut out = Days::new();
    for (suffix, keep, unit, scale) in [(" spot curve", SPOT_YEARS, "Y", 1.0), ("fwds, short end", FWD_MONTHS, "M", 12.0)] {
        // The 2009-2015 workbook has no short-end sheet.
        let Some(p) = path(suffix) else { continue };
        for (d, vals) in sheet(&rows(&entry(&mut z, &p)?, &shared)?)? {
            for (y, v) in vals {
                let n = (y * scale).round();
                if (y * scale - n).abs() < 1e-6 && keep.contains(&(n as u32)) {
                    let prefix = if unit == "Y" { "OIS" } else { "FWD" };
                    out.entry(d).or_default().insert(format!("{prefix}{n}{unit}"), v);
                }
            }
        }
    }
    if out.is_empty() {
        bail!("boe: no curve values found in the workbook");
    }
    Ok(out)
}

/// Every OIS workbook in a zip from the Bank.
fn zip_days(bytes: &[u8]) -> Result<Days> {
    let mut z = zip::ZipArchive::new(std::io::Cursor::new(bytes))?;
    let mut out = Days::new();
    let names: Vec<String> = z.file_names().filter(|n| n.starts_with("OIS daily data")).map(String::from).collect();
    if names.is_empty() {
        bail!("boe: no OIS workbook in the zip");
    }
    for n in names {
        let mut b = Vec::new();
        z.by_name(&n)?.read_to_end(&mut b)?;
        out.extend(workbook(&b)?);
    }
    Ok(out)
}

/// A zip's values, kept on disk and fetched again once older than `max_age` (seconds).
async fn kept(file: &str, max_age: u64) -> Result<Days> {
    let dir = crate::config::home().join("cache").join("boe");
    let path = dir.join(format!("{file}.json"));
    let age = std::fs::metadata(&path).and_then(|m| m.modified()).ok().and_then(|t| t.elapsed().ok());
    if age.is_some_and(|a| a.as_secs() < max_age) {
        return Ok(serde_json::from_str(&std::fs::read_to_string(&path)?)?);
    }
    let url = format!("{BASE}/{file}.zip");
    let r = client().get(&url).send().await?;
    if !r.status().is_success() {
        bail!("boe: HTTP {} for {url}", r.status().as_u16());
    }
    let bytes = r.bytes().await?;
    let days = tokio::task::spawn_blocking(move || zip_days(&bytes)).await??;
    std::fs::create_dir_all(&dir)?;
    std::fs::write(&path, serde_json::to_string(&days)?)?;
    Ok(days)
}

/// Archive and current month together. The archive (2009 to the end of last month) is fetched
/// again, at most daily, once it lacks last month.
async fn all_days() -> Result<Days> {
    static LOCK: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());
    let _guard = LOCK.lock().await;
    let mut days = kept("oisddata", u64::MAX).await?;
    let month_start = chrono::Utc::now().date_naive().with_day(1).unwrap();
    if days.keys().last().is_none_or(|d| *d < month_start - Duration::days(7)) {
        days = kept("oisddata", 86_400).await?;
    }
    days.extend(kept("latest-yield-curve-data", 3600).await?);
    Ok(days)
}

/// The value of an id on one day; forwards from spot rates, continuously compounded.
fn value(v: &BTreeMap<String, f64>, id: &str) -> Option<f64> {
    let z = |y: u32| v.get(&format!("OIS{y}Y")).copied();
    match id {
        "FWD1Y1Y" => Some(2.0 * z(2)? - z(1)?),
        "FWD5Y5Y" => Some((10.0 * z(10)? - 5.0 * z(5)?) / 5.0),
        _ => v.get(id).copied(),
    }
}

async fn series(symbol: &str, start: i64, end: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    if !LIST.iter().any(|(id, _)| *id == s) {
        bail!("boe: unknown series '{symbol}' ({})", LIST.iter().map(|x| x.0).collect::<Vec<_>>().join(", "));
    }
    let (first, last) = days::span(start, end);
    let pts: Vec<MetricPoint> = all_days().await?.range(first..=last).filter_map(|(d, v)| Some(MetricPoint { timestamp: day_ms(*d), value: value(v, &s)? })).collect();
    if pts.is_empty() {
        bail!("boe: no {s} values between {first} and {last}");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for Boe {
    fn id(&self) -> &'static str {
        "boe"
    }
    fn describe(&self) -> &'static str {
        "Bank of England UK OIS (SONIA) curve: spot rates, 1y1y and 5y5y forwards, short-end forwards, daily"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["fitted curve, continuously compounded, published next morning".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, lookback(tf, range), range.end_ms()).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, now_ms() - 10 * DAY_MS, now_ms()).await?, "%")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("boe", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SHEET: &str = r#"<worksheet><sheetData>
        <row r="3"><c r="A3" t="s"><v>0</v></c><c r="B3"><f>B4*12</f><v>1.0000000400000015</v></c></row>
        <row r="4"><c r="A4" t="s"><v>1</v></c><c r="B4"><v>8.3333333333333329E-2</v></c><c r="C4"><v>0.25</v></c><c r="D4"><v>1</v></c></row>
        <row r="5"><c r="A5" t="e"><v>#VALUE!</v></c></row>
        <row r="7"><c r="A7"><v>46358</v></c><c r="B7"><v>4.1583782224291594</v></c><c r="C7"><v>4.377</v></c><c r="D7"/></row>
        </sheetData></worksheet>"#;

    #[test]
    fn reads_a_sheet_under_its_years_header() {
        let shared = vec!["months:".to_string(), "years:".to_string()];
        let s = sheet(&rows(SHEET, &shared).unwrap()).unwrap();
        let d = NaiveDate::from_ymd_opt(2026, 12, 2).unwrap();
        assert_eq!(s.len(), 1);
        assert_eq!(s[&d].len(), 2);
        assert!((s[&d][0].0 * 12.0 - 1.0).abs() < 1e-9 && s[&d][0].1 == 4.1583782224291594);
    }

    #[test]
    fn forwards_from_spot() {
        let v: BTreeMap<String, f64> = [("OIS1Y", 4.0), ("OIS2Y", 4.5), ("OIS5Y", 4.6), ("OIS10Y", 4.8)].iter().map(|(k, x)| (k.to_string(), *x)).collect();
        assert_eq!(value(&v, "FWD1Y1Y"), Some(5.0));
        assert!((value(&v, "FWD5Y5Y").unwrap() - 5.0).abs() < 1e-12);
        assert_eq!(value(&v, "FWD3M"), None);
    }
}
