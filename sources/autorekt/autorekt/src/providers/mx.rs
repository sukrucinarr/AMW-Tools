//! Montreal Exchange daily settlement data for Three-Month CORRA futures (CRA), the market's path
//! for the Bank of Canada policy rate. `mx:CRA` is the front contract (nearest expiry), `mx:CRA2`
//! to `mx:CRA8` the next ones, and `mx:CRAZ26` a contract by code; each value is the implied
//! 3-month CORRA rate, 100 minus the settlement price, in percent. A contract covers the three
//! months up to its expiry, so the front one is mostly fixed by CORRA already published. Metrics:
//! `#settlement` (price), `#open_interest` and `#volume` (contracts).

use super::*;
use crate::http::get_text;
use chrono::NaiveDate;
use std::collections::BTreeMap;

pub struct Mx;

/// (contract, expiry, settlement price, open interest, volume)
type Row = (String, NaiveDate, f64, f64, f64);

/// The settled CRA futures rows of a historical-data CSV, by day.
fn parse(text: &str) -> Result<BTreeMap<NaiveDate, Vec<Row>>> {
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let h = rd.headers()?.clone();
    let col = |name: &str| h.iter().position(|c| c == name).ok_or_else(|| anyhow::anyhow!("mx: column '{name}' missing"));
    let (date, sym, kind, exp, settle, oi, vol) = (col("Date")?, col("Symbol")?, col("Ins. Type")?, col("Expiry Date")?, col("Settlement Price")?, col("Open Interest")?, col("Volume")?);
    let mut out: BTreeMap<NaiveDate, Vec<Row>> = BTreeMap::new();
    for r in rd.records() {
        let r = r?;
        // Instrument type 1 is the outright future (spreads and options have others).
        if &r[kind] != "1" {
            continue;
        }
        let d = |i: usize| NaiveDate::parse_from_str(&r[i], "%Y-%m-%d").map_err(|_| anyhow::anyhow!("mx: unreadable date '{}'", &r[i]));
        let n = |i: usize| r[i].parse::<f64>().map_err(|_| anyhow::anyhow!("mx: unreadable number '{}'", &r[i]));
        let price = n(settle)?;
        // A contract not settled that day has price 0.
        if price > 0.0 {
            out.entry(d(date)?).or_default().push((r[sym].to_string(), d(exp)?, price, n(oi)?, n(vol)?));
        }
    }
    Ok(out)
}

async fn fetch(a: NaiveDate, b: NaiveDate) -> Result<BTreeMap<NaiveDate, Vec<Row>>> {
    parse(&get_text(&format!("https://www.m-x.ca/en/trading/data/historical?symbol=CRA&from={a}&to={b}&dnld=1")).await?)
}

/// The row an id names on one day: by code, or the n-th unexpired contract.
fn pick<'a>(id: &str, day: NaiveDate, rows: &'a [Row]) -> Option<&'a Row> {
    let nth: Option<usize> = match id.strip_prefix("CRA")? {
        "" => Some(1),
        n => n.parse().ok(),
    };
    match nth {
        Some(n) => {
            let mut live: Vec<&Row> = rows.iter().filter(|r| r.1 > day).collect();
            live.sort_by_key(|r| r.1);
            live.get(n.checked_sub(1)?).copied()
        }
        None => rows.iter().find(|r| r.0 == id),
    }
}

async fn series(symbol: &str, metric: Option<&str>, start: i64, end: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    if !s.starts_with("CRA") {
        bail!("mx: unknown series '{symbol}' (CRA, CRA2 ... CRA8, or a contract like CRAZ26)");
    }
    let field = |r: &Row| match metric {
        None => Ok(100.0 - r.2),
        Some("settlement") => Ok(r.2),
        Some("open_interest") => Ok(r.3),
        Some("volume") => Ok(r.4),
        Some(m) => bail!("mx: unknown metric '{m}' (supported: settlement, open_interest, volume)"),
    };
    let (first, last) = days::span(start, end);
    let got = days::cached("mx", first, last, 3660, fetch).await?;
    let mut pts = Vec::new();
    for (d, rows) in &got {
        if let Some(r) = pick(&s, *d, rows) {
            pts.push(MetricPoint { timestamp: day_ms(*d), value: field(r)? });
        }
    }
    if pts.is_empty() {
        bail!("mx: no {s} settlements between {first} and {last}");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for Mx {
    fn id(&self) -> &'static str {
        "mx"
    }
    fn describe(&self) -> &'static str {
        "Montreal Exchange Three-Month CORRA futures: implied CORRA rates (Bank of Canada path), settlement, open interest"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["settlement", "open_interest", "volume"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["100 - settlement price, previous business day".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, lookback(tf, range), range.end_ms()).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, now_ms() - 10 * DAY_MS, now_ms()).await?, "%")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), lookback(tf, range), range.end_ms()).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("CRA", "Three-Month CORRA futures, front contract: implied CORRA % (100 - settlement), Bank of Canada path, #settlement #open_interest #volume"),
            ("CRA2", "Three-Month CORRA futures, second contract: implied CORRA %"),
            ("CRA3", "Three-Month CORRA futures, third contract: implied CORRA %"),
            ("CRA4", "Three-Month CORRA futures, fourth contract: implied CORRA %"),
        ];
        Ok(list_static("mx", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CSV: &str = "\"Date\",\"Symbol\",\"Expiry Date\",\"Ins. Type\",\"Volume\",\"Settlement Price\",\"Open Interest\"\n\
        \"2026-11-25\",\"CRAZ26\",\"2027-03-17\",1,59568,97.185,347565\n\
        \"2026-11-25\",\"CRAU26\",\"2026-12-16\",1,4052,97.5675,248137\n\
        \"2026-11-25\",\"CRAH30\",\"2030-06-19\",1,0,0,0\n";

    #[test]
    fn picks_contracts_by_rank_and_code() {
        let days = parse(CSV).unwrap();
        let d = NaiveDate::from_ymd_opt(2026, 11, 25).unwrap();
        let rows = &days[&d];
        assert_eq!(rows.len(), 2);
        assert_eq!(pick("CRA", d, rows).unwrap().0, "CRAU26");
        assert_eq!(pick("CRA2", d, rows).unwrap().3, 347565.0);
        assert_eq!(pick("CRAZ26", d, rows).unwrap().2, 97.185);
        assert!(pick("CRA3", d, rows).is_none());
        let later = NaiveDate::from_ymd_opt(2026, 12, 16).unwrap();
        assert_eq!(pick("CRA", later, rows).unwrap().0, "CRAZ26");
    }
}
