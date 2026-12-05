//! US Treasury International Capital (TIC) data, monthly, about seven weeks behind.
//! `tic:FOREIGN_UST_HOLDINGS` is foreign holdings of long-term Treasury notes and bonds, $bn
//! (`#official`: foreign official holders only); `tic:FOREIGN_UST_NET` is foreign net purchases
//! of them in the month, $bn (positive = foreigners bought, negative = sold; `#official`).
//! `tic:HOLDER_JAPAN` (also HOLDER_CHINA_MAINLAND, HOLDER_UNITED_KINGDOM, ... one per country
//! of the major-holders table) is that country's holdings of all Treasuries incl. bills, $bn,
//! for the last 13 months only.

use super::*;

pub struct Tic;

const BASE: &str = "https://ticdata.treasury.gov/resource-center/data-chart-center/tic/Documents";

const LIST: &[(&str, &str)] = &[
    ("FOREIGN_UST_HOLDINGS", "foreign holdings of long-term Treasury notes and bonds (TIC), monthly, $bn; #official"),
    ("FOREIGN_UST_NET", "foreign net purchases of long-term Treasuries (TIC flows, + = bought), monthly, $bn; #official"),
    ("HOLDER_JAPAN", "Japan's holdings of Treasuries (major foreign holders, TIC table 5), monthly, $bn"),
    ("HOLDER_CHINA_MAINLAND", "China's holdings of Treasuries (major foreign holders), monthly, $bn"),
    ("HOLDER_UNITED_KINGDOM", "United Kingdom's holdings of Treasuries (major foreign holders), monthly, $bn"),
    ("HOLDER_CAYMAN_ISLANDS", "Cayman Islands' holdings of Treasuries (hedge funds; major foreign holders), monthly, $bn"),
    ("HOLDER_GRAND_TOTAL", "all foreign holdings of Treasuries incl. bills (major foreign holders total), monthly, $bn"),
];

/// "China, Mainland" → "CHINA_MAINLAND".
fn key(country: &str) -> String {
    country.split(|c: char| !c.is_ascii_alphanumeric()).filter(|w| !w.is_empty()).collect::<Vec<_>>().join("_").to_uppercase()
}

fn month_end(ym: &str) -> Option<chrono::NaiveDate> {
    let first = chrono::NaiveDate::parse_from_str(&format!("{ym}-01"), "%Y-%m-%d").ok()?;
    first.checked_add_months(chrono::Months::new(1))?.pred_opt()
}

/// Table 1: one row per country and month; `field` is a column name from its code header row.
fn table1(text: &str, country: &str, field: &str) -> Result<Vec<MetricPoint>> {
    let rows: Vec<Vec<&str>> = text.lines().map(|l| l.trim_end_matches('\r').split('\t').collect()).collect();
    let head = rows.iter().find(|r| r.first() == Some(&"country")).ok_or_else(|| anyhow::anyhow!("tic: table 1 has no column-code header row"))?;
    let col = |n: &str| head.iter().position(|c| *c == n).ok_or_else(|| anyhow::anyhow!("tic: column '{n}' missing from table 1"));
    let (date, value) = (col("date")?, col(field)?);
    rows.iter()
        .filter(|r| r.first() == Some(&country))
        // Months at a series break carry holdings only; their flows read "n.a.".
        .filter(|r| r.get(value).map(|v| v.trim()) != Some("n.a."))
        .map(|r| {
            let d = r.get(date).and_then(|d| month_end(d)).ok_or_else(|| anyhow::anyhow!("tic: bad month in table 1 row {r:?}"))?;
            Ok(MetricPoint { timestamp: day_ms(d), value: r.get(value).unwrap_or(&"").trim().parse::<f64>().map_err(|e| anyhow::anyhow!("tic: bad value in table 1 row {r:?}: {e}"))? / 1e3 })
        })
        .collect()
}

/// Table 5: one row per country, one column per month, $bn.
fn table5(text: &str, symbol: &str) -> Result<Vec<MetricPoint>> {
    let rows: Vec<Vec<&str>> = text.lines().map(|l| l.trim_end_matches('\r').split('\t').collect()).collect();
    let head = rows.iter().find(|r| r.first() == Some(&"Country")).ok_or_else(|| anyhow::anyhow!("tic: table 5 has no header row"))?;
    let row = rows.iter().find(|r| r.first().is_some_and(|c| format!("HOLDER_{}", key(c)) == symbol));
    let Some(row) = row else {
        let names: Vec<String> = rows.iter().skip_while(|r| r.first() != Some(&"Country")).skip(1).take_while(|r| r.len() > 1 && !r[0].is_empty()).map(|r| format!("HOLDER_{}", key(r[0]))).collect();
        bail!("tic: unknown holder '{symbol}' (one of {})", names.join(", "));
    };
    head.iter()
        .zip(row.iter())
        .skip(1)
        .filter(|(m, v)| !m.is_empty() && !v.trim().is_empty())
        .map(|(m, v)| {
            let d = month_end(m).ok_or_else(|| anyhow::anyhow!("tic: bad month '{m}' in table 5"))?;
            Ok(MetricPoint { timestamp: day_ms(d), value: v.trim().parse().map_err(|e| anyhow::anyhow!("tic: bad value '{v}' in table 5: {e}"))? })
        })
        .collect()
}

async fn series(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let country = match metric {
        None => "Grand Total",
        Some("official") if !s.starts_with("HOLDER_") => "Of Which: Foreign Official",
        Some(m) => bail!("tic: unknown metric '{m}' for {s} (FOREIGN_UST_HOLDINGS and FOREIGN_UST_NET have #official)"),
    };
    let mut pts = match s.as_str() {
        "FOREIGN_UST_HOLDINGS" | "FOREIGN_UST_NET" => {
            let field = if s == "FOREIGN_UST_NET" { "for_lt_treas_net" } else { "for_lt_treas_pos" };
            table1(&cached_text("tic/slt_table1.txt", 86400, &format!("{BASE}/slt_table1.txt")).await?, country, field)?
        }
        _ if s.starts_with("HOLDER_") => table5(&cached_text("tic/slt_table5.txt", 86400, &format!("{BASE}/slt_table5.txt")).await?, &s)?,
        _ => bail!("tic: unknown series '{symbol}' (FOREIGN_UST_HOLDINGS, FOREIGN_UST_NET, HOLDER_JAPAN, ...)"),
    };
    pts.retain(|p| p.timestamp >= start);
    pts.sort_by_key(|p| p.timestamp);
    Ok(pts)
}

/// Monthly data: look back by months.
fn start(range: Range) -> i64 {
    range.start.unwrap_or_else(|| range.end_ms() - range.limit as i64 * 31 * DAY_MS)
}

#[async_trait]
impl Provider for Tic {
    fn id(&self) -> &'static str {
        "tic"
    }
    fn describe(&self) -> &'static str {
        "US Treasury TIC: foreign holdings and net purchases of Treasuries, major foreign holders, monthly"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["official"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["monthly, month-end, about seven weeks behind".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, start(range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, now_ms() - 150 * DAY_MS).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), start(range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("tic", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_both_tables() {
        let t1 = "Table 1\t\t\r\ncountry\tcountry_code\tdate\tfor_lt_treas_pos\tfor_lt_treas_net\r\nGrand Total\t99996\t2026-09\t7820405\t80766\r\nGrand Total\t99996\t2026-08\t7900000\t-1500\r\nGrand Total\t99996\t2023-01\t6364842\tn.a.\r\n";
        let p = table1(t1, "Grand Total", "for_lt_treas_net").unwrap();
        assert_eq!(p.len(), 2);
        assert!((p[0].value - 80.766).abs() < 1e-9);
        assert_eq!(p[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 9, 30).unwrap()));
        let t5 = "Table 5\r\nCountry\t2026-09\t2026-08\r\nJapan\t1063.1\t1068.3\r\nChina, Mainland\t563.9\t590.7\r\n\t\t\r\n";
        let h = table5(t5, "HOLDER_CHINA_MAINLAND").unwrap();
        assert_eq!(h[0].value, 563.9);
        assert!(table5(t5, "HOLDER_MARS").unwrap_err().to_string().contains("HOLDER_JAPAN"));
    }
}
