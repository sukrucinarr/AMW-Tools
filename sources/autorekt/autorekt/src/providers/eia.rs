//! U.S. Energy Information Administration weekly reports, from the keyless release files, which
//! hold the latest two weeks. `eia:NG_STORAGE` is working natural gas in underground storage,
//! lower 48 states, in Bcf (Thursday report for the week ending the previous Friday); `#change`
//! is the week's net change (negative = withdrawal) and `#vs_5y_avg` the gap to the five-year
//! average. `eia:CRUDE_STOCKS` (commercial crude excluding the SPR), `SPR_STOCKS`,
//! `GASOLINE_STOCKS`, `DISTILLATE_STOCKS`: million barrels (Wednesday report for the week ending
//! the previous Friday); `#change` is the week's change.

use super::*;
use serde_json::Value;

pub struct Eia;

const LIST: &[(&str, &str)] = &[
    ("NG_STORAGE", "natural gas storage, working gas lower 48, weekly, Bcf, metrics #change #vs_5y_avg"),
    ("CRUDE_STOCKS", "crude oil stocks, commercial excluding SPR, weekly inventories, million barrels, #change"),
    ("SPR_STOCKS", "Strategic Petroleum Reserve crude oil stocks, weekly, million barrels, #change"),
    ("GASOLINE_STOCKS", "motor gasoline stocks, weekly inventories, million barrels, #change"),
    ("DISTILLATE_STOCKS", "distillate fuel oil (diesel, heating oil) stocks, weekly inventories, million barrels, #change"),
];

/// Lower-48 storage for the week and the week before, or the week's change or gap to the
/// five-year average, from wngsr.json.
fn storage(json: &[u8], metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    let v: Value = serde_json::from_slice(json.strip_prefix(b"\xef\xbb\xbf").unwrap_or(json))?;
    let s = v["series"].as_array().and_then(|a| a.iter().find(|s| s["name"] == "total lower 48 states")).ok_or_else(|| anyhow::anyhow!("eia: no lower 48 series in the storage report"))?;
    let day = |k: &str| v[k].as_str().and_then(|d| chrono::NaiveDate::parse_from_str(d, "%Y-%m-%d").ok()).ok_or_else(|| anyhow::anyhow!("eia: storage report lacks '{k}'"));
    let (cur, prev) = (day("current_week")?, day("week_ago")?);
    let level = |d: chrono::NaiveDate| s["data"].as_array().into_iter().flatten().find(|p| p[0].as_str() == Some(&d.to_string())).and_then(|p| p[1].as_f64());
    let (Some(now), Some(before)) = (level(cur), level(prev)) else { bail!("eia: storage report lacks the levels for {cur} and {prev}") };
    let calc = |k: &str| s["calculated"][k].as_f64().ok_or_else(|| anyhow::anyhow!("eia: storage report lacks '{k}'"));
    Ok(match metric {
        None => vec![MetricPoint { timestamp: day_ms(prev), value: before }, MetricPoint { timestamp: day_ms(cur), value: now }],
        Some("change") => vec![MetricPoint { timestamp: day_ms(cur), value: calc("net_change")? }],
        Some("vs_5y_avg") => vec![MetricPoint { timestamp: day_ms(cur), value: now - calc("5yr-avg")? }],
        Some(m) => bail!("eia: unknown metric '{m}' for NG_STORAGE (supported: change, vs_5y_avg)"),
    })
}

/// One row of the stocks table in table1.csv (million barrels): this week and last, or the change.
fn stocks(csv_text: &str, row: &str, change: bool) -> Result<Vec<MetricPoint>> {
    let mut rd = csv::ReaderBuilder::new().has_headers(false).flexible(true).from_reader(csv_text.as_bytes());
    let mut recs = rd.records();
    let head = recs.next().ok_or_else(|| anyhow::anyhow!("eia: empty table1.csv"))??;
    let date = |i: usize| head.get(i).and_then(|d| chrono::NaiveDate::parse_from_str(d, "%m/%d/%y").ok()).ok_or_else(|| anyhow::anyhow!("eia: unexpected table1.csv header"));
    let (cur, prev) = (date(1)?, date(2)?);
    let num = |s: Option<&str>| s.and_then(|x| x.replace(',', "").parse::<f64>().ok());
    for r in recs {
        let r = r?;
        if r.get(0).map(str::trim) != Some(row) {
            continue;
        }
        let (Some(a), Some(b), Some(d)) = (num(r.get(1)), num(r.get(2)), num(r.get(3))) else { bail!("eia: unreadable '{row}' row") };
        return Ok(if change { vec![MetricPoint { timestamp: day_ms(cur), value: d }] } else { vec![MetricPoint { timestamp: day_ms(prev), value: b }, MetricPoint { timestamp: day_ms(cur), value: a }] });
    }
    bail!("eia: no '{row}' row in table1.csv")
}

async fn series(symbol: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    if s == "NG_STORAGE" {
        return storage(&cached_get("eia/wngsr.json", 6 * 3600, "https://ir.eia.gov/ngs/wngsr.json").await?, metric);
    }
    let row = match s.as_str() {
        "CRUDE_STOCKS" => "Commercial (Excluding SPR)",
        "SPR_STOCKS" => "Strategic Petroleum Reserve (SPR)",
        "GASOLINE_STOCKS" => "Total Motor Gasoline",
        "DISTILLATE_STOCKS" => "Distillate Fuel Oil",
        _ => bail!("eia: unknown series '{symbol}' (NG_STORAGE, CRUDE_STOCKS, SPR_STOCKS, GASOLINE_STOCKS, DISTILLATE_STOCKS)"),
    };
    let change = match metric {
        None => false,
        Some("change") => true,
        Some(m) => bail!("eia: unknown metric '{m}' for {s} (supported: change)"),
    };
    let body = cached_get("eia/table1.csv", 6 * 3600, "https://ir.eia.gov/wpsr/table1.csv").await?;
    stocks(&String::from_utf8_lossy(&body), row, change)
}

#[async_trait]
impl Provider for Eia {
    fn id(&self) -> &'static str {
        "eia"
    }
    fn describe(&self) -> &'static str {
        "U.S. EIA weekly natural gas storage and petroleum inventories (latest two weeks)"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["change", "vs_5y_avg"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("NG_STORAGE") { "Bcf, weekly, Thursday report".into() } else { "million barrels, weekly, Wednesday report".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("eia", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn storage_levels_and_change() {
        let j = "\u{feff}{\"current_week\":\"2026-11-27\",\"week_ago\":\"2026-11-20\",\"series\":[{\"name\":\"east region\",\"data\":[]},{\"name\":\"total lower 48 states\",\"calculated\":{\"5yr-avg\":3738,\"net_change\":-24},\"data\":[[\"2026-11-27\",3834],[\"2026-11-20\",3858],[\"2025-11-27\",3925]]}]}";
        let p = storage(j.as_bytes(), None).unwrap();
        assert_eq!(p.iter().map(|x| x.value).collect::<Vec<_>>(), vec![3858.0, 3834.0]);
        assert_eq!(storage(j.as_bytes(), Some("change")).unwrap()[0].value, -24.0);
        assert_eq!(storage(j.as_bytes(), Some("vs_5y_avg")).unwrap()[0].value, 96.0);
    }

    #[test]
    fn stocks_rows() {
        let t = "\"STUB_1\",\"11/27/26\",\"11/20/26\",\"Difference\",\"Percent Change\"\n\"Commercial (Excluding SPR)\",\"422.194\",\"418.906\",\"3.287\",\"0.800\"\n\"Total Stocks (Including SPR)\",\"1,495.197\",\"1,496.032\",\"-0.835\",\"-0.100\"\n\"STUB_1\",\"STUB_2\",\"11/27/26\"\n";
        let p = stocks(t, "Commercial (Excluding SPR)", false).unwrap();
        assert_eq!((p[1].value, p[0].value), (422.194, 418.906));
        assert_eq!(p[1].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 11, 27).unwrap()));
        assert_eq!(stocks(t, "Total Stocks (Including SPR)", true).unwrap()[0].value, -0.835);
        assert!(stocks(t, "Propane", false).is_err());
    }
}
