//! Swap rates, cross-currency basis and FX option flows from the trades dealers must report
//! publicly (CFTC Part 43, disseminated by DTCC). One value per business day from the end-of-day
//! files (RATES and FOREX), published after the session; the archive covers about the last year.
//!
//! - `dtcc:SOFR10Y` (also ESTR, SONIA, TONA; 1Y 2Y 3Y 5Y 7Y 10Y 15Y 20Y 30Y): median fixed rate, %,
//!   of new spot-starting overnight index swaps (OIS) executed on a swap execution facility, with
//!   no upfront payment and outside packages.
//! - `dtcc:SOFR5Y5Y` (also 1Y1Y 2Y1Y 2Y2Y 10Y10Y, same indexes): the same for forward-starting swaps.
//! - `dtcc:XCCY_JPYUSD5Y` (EURUSD, GBPUSD; 1Y 2Y 3Y 5Y 10Y): median cross-currency basis, bp on
//!   the non-USD overnight leg against SOFR, of spot-starting trades; negative = a premium paid to
//!   borrow dollars.
//! - `dtcc:FXOPT_USDJPY` (EURUSD, GBPUSD, USDCNY): notional of puts over calls on the pair, vanilla options.
//!
//! Every series has `#trades` and `#notional` (bn of the notional currency; sizes reported as capped,
//! such as `250,000,000+`, count at the cap). Swap spread: `(dtcc:SOFR10Y - fred:DGS10) * 100`.

use super::*;
use crate::http::client;
use chrono::{Datelike, NaiveDate};
use csv::StringRecord;
use futures::StreamExt;
use std::collections::BTreeMap;

mod fx;
mod rates;
mod xccy;

pub struct Dtcc;

/// The public archive keeps daily files for a little over a year.
const MAX_DAYS: i64 = 400;
/// Overnight indexes: name, currency, and the underlier labels reports use for them (both
/// spellings appear for the same swaps).
const INDEXES: &[(&str, &str, &[&str])] = &[
    ("SOFR", "USD", &["USD-SOFR-OIS Compound", "USD-SOFR-COMPOUND", "USD-SOFR"]),
    ("ESTR", "EUR", &["EUR-EuroSTR-OIS Compound", "EUR-EuroSTR-COMPOUND"]),
    ("SONIA", "GBP", &["GBP-SONIA-OIS Compound", "GBP-SONIA-COMPOUND"]),
    ("TONA", "JPY", &["JPY-TONA-OIS Compound", "JPY-TONA-OIS-COMPOUND"]),
];
const TENORS: &[u32] = &[1, 2, 3, 5, 7, 10, 15, 20, 30];
/// Forward-starting swaps: (years to the start, tenor in years).
const FORWARDS: &[(u32, u32)] = &[(1, 1), (2, 1), (2, 2), (5, 5), (10, 10)];
const BASIS_CCYS: &[&str] = &["EUR", "JPY", "GBP"];
const BASIS_TENORS: &[u32] = &[1, 2, 3, 5, 10];
/// FX option pairs as quoted (base, quote). Offshore yuan has no code of its own in the reports.
const FX_PAIRS: &[(&str, &str)] = &[("EUR", "USD"), ("USD", "JPY"), ("GBP", "USD"), ("USD", "CNY")];

/// One series on one day: the median (put/call ratio for FX options), the trades it used, and
/// their notional in bn.
#[derive(Debug, Clone, Copy, PartialEq, serde::Serialize, serde::Deserialize)]
struct Stat {
    value: f64,
    trades: usize,
    notional: f64,
}

type Day = BTreeMap<String, Stat>;

#[derive(Debug, Clone, Copy, PartialEq)]
enum Family {
    Swap,
    Forward,
    Basis,
    FxOption,
}

impl Family {
    fn of(symbol: &str) -> Family {
        if symbol.starts_with("XCCY_") {
            Family::Basis
        } else if symbol.starts_with("FXOPT_") {
            Family::FxOption
        } else if symbol.matches('Y').count() == 2 {
            Family::Forward
        } else {
            Family::Swap
        }
    }
    /// Days with fewer trades are left empty: a median of a handful of prints is noise.
    fn min_trades(self) -> usize {
        match self {
            // A basis print reported with the wrong sign moves a median of two to zero or flips it.
            Family::Swap | Family::Basis => 3,
            Family::Forward => 2,
            Family::FxOption => 5,
        }
    }
    fn file(self) -> &'static str {
        if self == Family::FxOption { "FOREX" } else { "RATES" }
    }
    fn unit(self) -> &'static str {
        match self {
            Family::Swap | Family::Forward => "%",
            Family::Basis => "bp",
            Family::FxOption => "ratio",
        }
    }
}

/// Every series id with its listing note.
fn catalogue() -> Vec<(String, String)> {
    let mut v = Vec::new();
    for (i, ccy, _) in INDEXES {
        for t in TENORS {
            v.push((format!("{i}{t}Y"), format!("{ccy} {i} swap rate {t}y (OIS), %")));
        }
        for (s, t) in FORWARDS {
            v.push((format!("{i}{s}Y{t}Y"), format!("{ccy} {i} {s}y{t}y forward-starting swap rate (OIS), %")));
        }
    }
    for c in BASIS_CCYS {
        for t in BASIS_TENORS {
            v.push((format!("XCCY_{c}USD{t}Y"), format!("{c}/USD cross-currency basis swap {t}y, bp on the {c} leg, negative = dollar premium")));
        }
    }
    for (b, q) in FX_PAIRS {
        v.push((format!("FXOPT_{b}{q}"), format!("{b}/{q} FX options put/call ratio (notional of puts / calls), #notional USD bn, #trades")));
    }
    v
}

fn notes_for(id: &str) -> String {
    let (symbol, metric) = id.split_once('#').unwrap_or((id, ""));
    let fam = Family::of(symbol);
    let n = fam.min_trades();
    match (metric, fam) {
        ("TRADES", _) => "number of reported trades, previous business day".into(),
        ("NOTIONAL", _) => "notional of reported trades, previous business day".into(),
        (_, Family::Swap) => format!("daily median of reported trades, previous business day; empty on days with fewer than {n} trades"),
        (_, Family::Forward) => format!("daily median of reported forward-starting trades, previous business day; thin: empty on days with fewer than {n} trades"),
        (_, Family::Basis) => format!(
            "spread on the {} leg, more negative = offshore dollars scarcer; daily median of spot-starting trades, previous business day; empty on days with fewer than {n} trades",
            symbol.get(5..8).unwrap_or("")
        ),
        (_, Family::FxOption) => {
            let (base, quote) = (symbol.get(6..9).unwrap_or(""), symbol.get(9..12).unwrap_or(""));
            format!("notional of puts on {base}/{quote} ({base} down) over calls, vanilla options, previous business day; empty on days with fewer than {n} trades")
        }
    }
}

/// Unit of `#notional` for a series.
pub fn notional_unit(symbol: &str) -> &'static str {
    let s = symbol.to_uppercase();
    let ccy = match Family::of(&s) {
        Family::Basis => s.get(5..8).unwrap_or(""),
        Family::FxOption => "USD",
        _ => INDEXES.iter().find(|(i, _, _)| s.starts_with(i)).map_or("", |x| x.1),
    };
    match ccy {
        "EUR" => "EUR bn",
        "JPY" => "JPY bn",
        "GBP" => "GBP bn",
        _ => "USD bn",
    }
}

/// Column positions the parsers read; both files share one layout. A missing column means the
/// file changed shape, which is an error.
struct Cols {
    action: usize,
    event: usize,
    exec: usize,
    eff: usize,
    exp: usize,
    platform: usize,
    package: usize,
    upfront: usize,
    fisn: usize,
    under: usize,
    n1: usize,
    n2: usize,
    c1: usize,
    c2: usize,
    fx1: usize,
    fx2: usize,
    s1: usize,
    s2: usize,
    sn1: usize,
    sn2: usize,
    put_ccy: usize,
    call_ccy: usize,
}

impl Cols {
    fn new(h: &StringRecord) -> Result<Cols> {
        let col = |name: &str| h.iter().position(|c| c == name).ok_or_else(|| anyhow::anyhow!("dtcc: column '{name}' missing from the daily file"));
        Ok(Cols {
            action: col("Action type")?,
            event: col("Event type")?,
            exec: col("Execution Timestamp")?,
            eff: col("Effective Date")?,
            exp: col("Expiration Date")?,
            platform: col("Platform identifier")?,
            package: col("Package indicator")?,
            upfront: col("Other payment type")?,
            fisn: col("UPI FISN")?,
            under: col("UPI Underlier Name")?,
            n1: col("Notional amount-Leg 1")?,
            n2: col("Notional amount-Leg 2")?,
            c1: col("Notional currency-Leg 1")?,
            c2: col("Notional currency-Leg 2")?,
            fx1: col("Fixed rate-Leg 1")?,
            fx2: col("Fixed rate-Leg 2")?,
            s1: col("Spread-Leg 1")?,
            s2: col("Spread-Leg 2")?,
            sn1: col("Spread notation-Leg 1")?,
            sn2: col("Spread notation-Leg 2")?,
            put_ccy: col("Put currency")?,
            call_ccy: col("Call currency")?,
        })
    }
    /// Execution date of a new trade executed in the few days up to the file's date `d`.
    /// Amendments, cancellations, non-trade events and late reports of old trades give None.
    fn new_trade(&self, r: &StringRecord, d: NaiveDate) -> Option<NaiveDate> {
        let x = date(&r[self.exec])?;
        let recent = x >= d - chrono::Duration::days(4) && x <= d + chrono::Duration::days(1);
        (&r[self.action] == "NEWT" && &r[self.event] == "TRAD" && recent).then_some(x)
    }
    /// Notional of the leg in `ccy`.
    fn notional(&self, r: &StringRecord, ccy: &str) -> Option<f64> {
        let i = if &r[self.c1] == ccy { self.n1 } else if &r[self.c2] == ccy { self.n2 } else { return None };
        amount(&r[i])
    }
}

/// The records of the CSV inside a day's archive, streamed (a day is tens of MB uncompressed).
fn each_record(zip_bytes: &[u8], mut f: impl FnMut(&Cols, &StringRecord)) -> Result<()> {
    let mut z = zip::ZipArchive::new(std::io::Cursor::new(zip_bytes))?;
    let mut rd = csv::Reader::from_reader(z.by_index(0)?);
    let c = Cols::new(rd.headers()?)?;
    for rec in rd.records() {
        f(&c, &rec?);
    }
    Ok(())
}

fn date(s: &str) -> Option<NaiveDate> {
    NaiveDate::parse_from_str(s.get(..10)?, "%Y-%m-%d").ok()
}

/// A reported amount such as `27,000,000`. Sizes above the reporting cap read `250,000,000+`
/// and count at the cap; placeholders (`99,999,999,999,999,999,999.99999`) are not amounts.
fn amount(s: &str) -> Option<f64> {
    s.trim_end_matches('+').replace(',', "").parse::<f64>().ok().filter(|v| *v > 0.0 && *v < 1e14)
}

fn years(a: NaiveDate, b: NaiveDate) -> f64 {
    (b - a).num_days() as f64 / 365.25
}

fn near(years: f64, target: u32, tolerance: f64) -> bool {
    (years - target as f64).abs() < tolerance
}

fn median(mut v: Vec<f64>) -> f64 {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let n = v.len();
    if n % 2 == 1 { v[n / 2] } else { (v[n / 2 - 1] + v[n / 2]) / 2.0 }
}

/// Per series: median of the values, trade count, and notional summed in bn.
fn summarise(groups: BTreeMap<String, Vec<(f64, f64)>>) -> Day {
    groups
        .into_iter()
        .map(|(k, v)| {
            let notional = v.iter().map(|p| p.1).sum::<f64>() / 1e9;
            (k, Stat { value: median(v.iter().map(|p| p.0).collect()), trades: v.len(), notional })
        })
        .collect()
}

/// One business day's figures from one file (RATES or FOREX), cached on disk once fetched, so
/// every series of that file shares a single download per day.
async fn day(file: &'static str, d: NaiveDate) -> Result<Option<Day>> {
    let dir = crate::config::home().join("cache").join("dtcc").join(file.to_lowercase());
    let path = dir.join(format!("{}.json", d.format("%Y%m%d")));
    if let Ok(t) = std::fs::read_to_string(&path) {
        return Ok(Some(serde_json::from_str(&t)?));
    }
    let url = format!("https://kgc0418-tdw-data-0.s3.amazonaws.com/cftc/eod/CFTC_CUMULATIVE_{file}_{}.zip", d.format("%Y_%m_%d"));
    let mut tries = 0;
    let bytes = loop {
        tries += 1;
        let r = client().get(&url).send().await;
        match r {
            Ok(r) if r.status().as_u16() == 404 || r.status().as_u16() == 403 => return Ok(None), // holiday, or not yet published
            Ok(r) if r.status().is_success() => match r.bytes().await {
                Ok(b) => break b,
                Err(e) if tries >= 3 => return Err(e.into()),
                Err(_) => {}
            },
            Ok(r) if tries >= 3 => bail!("dtcc: HTTP {} for {url}", r.status().as_u16()),
            Err(e) if tries >= 3 => return Err(e.into()),
            _ => {}
        }
        tokio::time::sleep(std::time::Duration::from_millis(500 * tries)).await;
    };
    let v = tokio::task::spawn_blocking(move || if file == "FOREX" { fx::parse(&bytes, d) } else { rates::parse(&bytes, d) }).await??;
    let _ = std::fs::create_dir_all(&dir);
    let _ = std::fs::write(&path, serde_json::to_string(&v)?);
    Ok(Some(v))
}

async fn series(symbol: &str, metric: Option<&str>, start: i64, end: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    if !catalogue().iter().any(|(id, _)| *id == s) {
        bail!("dtcc: unknown series '{symbol}' (SOFR|ESTR|SONIA|TONA + 1Y..30Y, forward-starting 1Y1Y 2Y1Y 2Y2Y 5Y5Y 10Y10Y, XCCY_EURUSD|JPYUSD|GBPUSD + 1Y 2Y 3Y 5Y 10Y, FXOPT_EURUSD|USDJPY|GBPUSD|USDCNY)");
    }
    let fam = Family::of(&s);
    let pick: fn(&Stat) -> f64 = match metric {
        None => |x| x.value,
        Some("put_call") if fam == Family::FxOption => |x| x.value,
        Some("trades") => |x| x.trades as f64,
        Some("notional") => |x| x.notional,
        Some(m) => bail!("dtcc: unknown metric '{m}' for {s} (supported: trades, notional; put_call on FXOPT_ series)"),
    };
    let today = chrono::Utc::now().date_naive();
    let first = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().date_naive().max(today - chrono::Duration::days(MAX_DAYS));
    let last = chrono::DateTime::from_timestamp_millis(end).unwrap_or_default().date_naive().min(today.pred_opt().unwrap());
    let dates: Vec<NaiveDate> = first.iter_days().take_while(|d| *d <= last).filter(|d| d.weekday().number_from_monday() <= 5).collect();
    let file = fam.file();
    let days: Vec<(NaiveDate, Result<Option<Day>>)> = futures::stream::iter(dates).map(|d| async move { (d, day(file, d).await) }).buffer_unordered(6).collect().await;
    let mut pts = Vec::new();
    for (d, r) in days {
        if let Some(x) = r?.and_then(|v| v.get(&s).copied()).filter(|x| x.trades >= fam.min_trades()) {
            pts.push(MetricPoint { timestamp: day_ms(d), value: pick(&x) });
        }
    }
    if pts.is_empty() {
        bail!("dtcc: no day with at least {} {s} trades between {first} and {last}", fam.min_trades());
    }
    pts.sort_by_key(|p| p.timestamp);
    Ok(pts)
}

#[async_trait]
impl Provider for Dtcc {
    fn id(&self) -> &'static str {
        "dtcc"
    }
    fn describe(&self) -> &'static str {
        "Swap rates (OIS, forward-starting), cross-currency basis and FX option put/call from publicly reported trades (DTCC, CFTC Part 43), daily"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["trades", "notional", "put_call"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        vec![notes_for(&s.to_uppercase())]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, lookback(tf, range), range.end_ms()).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, now_ms() - 7 * DAY_MS, now_ms()).await?, Family::of(&symbol.to_uppercase()).unit())
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), lookback(tf, range), range.end_ms()).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let all = catalogue();
        let items: Vec<(&str, &str)> = all.iter().map(|(a, b)| (a.as_str(), b.as_str())).collect();
        Ok(list_static("dtcc", &items, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    /// A day's archive holding `rows` under the header of the columns the parsers read.
    pub(super) fn archive(rows: &[&str]) -> Vec<u8> {
        let header = "Action type,Event type,Execution Timestamp,Effective Date,Expiration Date,Platform identifier,Package indicator,Other payment type,UPI FISN,UPI Underlier Name,Notional amount-Leg 1,Notional amount-Leg 2,Notional currency-Leg 1,Notional currency-Leg 2,Fixed rate-Leg 1,Fixed rate-Leg 2,Spread-Leg 1,Spread-Leg 2,Spread notation-Leg 1,Spread notation-Leg 2,Put currency,Call currency";
        let mut w = zip::ZipWriter::new(std::io::Cursor::new(Vec::new()));
        w.start_file("day.csv", zip::write::SimpleFileOptions::default()).unwrap();
        writeln!(w, "{header}").unwrap();
        for r in rows {
            writeln!(w, "{r}").unwrap();
        }
        w.finish().unwrap().into_inner()
    }

    #[test]
    fn amounts() {
        assert_eq!(amount("27,000,000"), Some(27e6));
        assert_eq!(amount("250,000,000+"), Some(250e6));
        assert_eq!(amount("99,999,999,999,999,999,999.99999"), None);
        assert_eq!(amount(""), None);
    }

    #[test]
    fn families_and_catalogue() {
        assert_eq!(Family::of("SOFR10Y"), Family::Swap);
        assert_eq!(Family::of("SOFR5Y5Y"), Family::Forward);
        assert_eq!(Family::of("XCCY_JPYUSD5Y"), Family::Basis);
        assert_eq!(Family::of("FXOPT_USDJPY"), Family::FxOption);
        let c = catalogue();
        for id in ["SOFR10Y", "TONA30Y", "ESTR5Y5Y", "XCCY_GBPUSD10Y", "FXOPT_USDCNY"] {
            assert!(c.iter().any(|(x, _)| x == id), "{id}");
        }
        assert_eq!(notional_unit("XCCY_JPYUSD5Y"), "JPY bn");
        assert_eq!(notional_unit("SONIA2Y"), "GBP bn");
        assert_eq!(notional_unit("FXOPT_EURUSD"), "USD bn");
    }
}
