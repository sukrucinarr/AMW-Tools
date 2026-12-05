//! Federal Reserve Bank of Cleveland inflation nowcasts, in percent, one per business day:
//! `cleveland:CPI_NOWCAST` (also CORE_CPI_NOWCAST, PCE_NOWCAST, CORE_PCE_NOWCAST) is the day's
//! nowcast of the current calendar month's change over the previous month (not annualized).
//! `#yoy` is the current month's change over a year earlier, `#qoq` the current quarter's
//! annualized change, and `#next` the month-over-month nowcast of the next official release (the
//! oldest month not yet published).

use super::*;
use std::collections::BTreeMap;

pub struct Cleveland;

const LIST: &[(&str, &str)] = &[
    ("CPI_NOWCAST", "inflation nowcast, CPI, current month m/m %, metrics #yoy #qoq #next"),
    ("CORE_CPI_NOWCAST", "inflation nowcast, core CPI, current month m/m %, metrics #yoy #qoq #next"),
    ("PCE_NOWCAST", "inflation nowcast, PCE price index, current month m/m %, metrics #yoy #qoq #next"),
    ("CORE_PCE_NOWCAST", "inflation nowcast, core PCE, current month m/m %, metrics #yoy #qoq #next"),
];

/// Nowcast dates in a chart carry month/day only; the year follows from the target period
/// (every nowcast is made during or within a few months after it).
fn date(label: &str, year: i32, first_month: u32) -> Option<chrono::NaiveDate> {
    let (m, d) = label.split_once('/')?;
    let (m, d): (u32, u32) = (m.parse().ok()?, d.parse().ok()?);
    chrono::NaiveDate::from_ymd_opt(if m >= first_month { year } else { year + 1 }, m, d)
}

/// Year and first month of a target period: "2026-12" (a month) or "2026:Q4" (a quarter).
fn target(sub: &str) -> Option<(i32, u32)> {
    let p = sub.get(5..)?;
    let m = match p.strip_prefix('Q') {
        Some(q) => q.parse::<u32>().ok()? * 3 - 2,
        None => p.parse().ok()?,
    };
    Some((sub.get(..4)?.parse().ok()?, m))
}

/// One nowcast per date for `name` ("CPI Inflation", ...): from the newest target period that
/// has a value that day, or with `oldest` the oldest one.
fn parse(json: &[u8], name: &str, oldest: bool) -> Result<Vec<MetricPoint>> {
    let charts: Vec<serde_json::Value> = serde_json::from_slice(json.strip_prefix(b"\xef\xbb\xbf").unwrap_or(json))?;
    // date -> (target period, value)
    let mut by_day: BTreeMap<chrono::NaiveDate, ((i32, u32), f64)> = BTreeMap::new();
    for c in &charts {
        let sub = c["chart"]["subcaption"].as_str().unwrap_or("");
        let Some((year, first_month)) = target(sub) else { bail!("cleveland: unexpected target period '{sub}'") };
        let Some(ds) = c["dataset"].as_array().and_then(|v| v.iter().find(|d| d["seriesname"] == name)) else { continue };
        for x in ds["data"].as_array().into_iter().flatten() {
            let Ok(v) = x["value"].as_str().unwrap_or("").parse::<f64>() else { continue };
            let Some(d) = x["tooltext"].as_str().and_then(|t| t.split("{br}").nth(1)).and_then(|l| date(l, year, first_month)) else { continue };
            let period = (year, first_month);
            match by_day.get(&d) {
                Some((t, _)) if (oldest && *t < period) || (!oldest && *t > period) => {}
                _ => {
                    by_day.insert(d, (period, v));
                }
            }
        }
    }
    if by_day.is_empty() {
        bail!("cleveland: no '{name}' nowcasts in the file");
    }
    Ok(by_day.into_iter().map(|(d, (_, v))| MetricPoint { timestamp: day_ms(d), value: v }).collect())
}

async fn series(symbol: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    let name = match symbol.to_uppercase().as_str() {
        "CPI_NOWCAST" => "CPI Inflation",
        "CORE_CPI_NOWCAST" => "Core CPI Inflation",
        "PCE_NOWCAST" => "PCE Inflation",
        "CORE_PCE_NOWCAST" => "Core PCE Inflation",
        _ => bail!("cleveland: unknown series '{symbol}' (CPI_NOWCAST, CORE_CPI_NOWCAST, PCE_NOWCAST, CORE_PCE_NOWCAST)"),
    };
    let file = match metric {
        None | Some("next") => "month",
        Some("yoy") => "year",
        Some("qoq") => "quarter",
        Some(m) => bail!("cleveland: unknown metric '{m}' (supported: yoy, qoq, next)"),
    };
    let url = format!("https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_{file}.json?sc_lang=en");
    // Several MB each, revised once a business day.
    let body = cached_get(&format!("cleveland/{file}.json"), 6 * 3600, &url).await?;
    parse(&body, name, metric == Some("next"))
}

#[async_trait]
impl Provider for Cleveland {
    fn id(&self) -> &'static str {
        "cleveland"
    }
    fn describe(&self) -> &'static str {
        "Cleveland Fed inflation nowcasts: CPI, core CPI, PCE, core PCE, daily"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["yoy", "qoq", "next"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["nowcast for the current month, change m/m, updated each business day".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None).await?, "%")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("cleveland", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE: &str = r#"[
      {"chart":{"subcaption":"2026-11"},"dataset":[{"seriesname":"CPI Inflation","data":[
        {"value":"-0.0009","tooltext":"CPI Inflation{br}11/30{br}-0.0009{br}"},
        {"value":"-0.0619","tooltext":"CPI Inflation{br}12/03{br}-0.0619{br}"}]}]},
      {"chart":{"subcaption":"2026-12"},"dataset":[{"seriesname":"CPI Inflation","data":[
        {"value":"0.4158","tooltext":"CPI Inflation{br}12/03{br}0.4158{br}"},
        {"value":"","tooltext":"CPI Inflation{br}12/04{br}{br}"}]}]},
      {"chart":{"subcaption":"2026:Q4"},"dataset":[{"seriesname":"CPI Inflation","data":[
        {"value":"4.1171","tooltext":"CPI Inflation{br}01/05{br}4.1171{br}"}]}]}
    ]"#;

    #[test]
    fn newest_target_per_day() {
        let p = parse(SAMPLE.as_bytes(), "CPI Inflation", false).unwrap();
        let d = |s: &str| day_ms(chrono::NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap());
        assert_eq!(p.len(), 3);
        assert_eq!((p[0].timestamp, p[0].value), (d("2026-11-30"), -0.0009));
        assert_eq!((p[1].timestamp, p[1].value), (d("2026-12-03"), 0.4158));
        // A quarter's nowcasts run into the next year.
        assert_eq!(p[2].timestamp, d("2027-01-05"));
        let next = parse(SAMPLE.as_bytes(), "CPI Inflation", true).unwrap();
        assert_eq!(next[1].value, -0.0619);
        assert!(parse(SAMPLE.as_bytes(), "Core PCE Inflation", false).is_err());
    }
}
