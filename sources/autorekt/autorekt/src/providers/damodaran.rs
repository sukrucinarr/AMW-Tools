//! Aswath Damodaran's implied equity risk premium for the S&P 500 (NYU Stern), monthly since
//! 2008-09, from ERPbymonth.xlsx. `damodaran:ERP` is the implied ERP on trailing twelve-month
//! cash yields, in percent, estimated at the start of each month; `#expected_return` is the
//! implied expected return on stocks (ERP plus the riskless rate), %.

use super::*;
use crate::http::client;

pub struct Damodaran;

/// Monthly points of one column, in percent, from the "Historical ERP" sheet.
fn parse(sheet: &crate::xlsx::Sheet, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    let column = match metric {
        None => "ERP (T12m)",
        Some("expected_return") => "Expected Return",
        Some(m) => bail!("damodaran: unknown metric '{m}' (supported: expected_return)"),
    };
    let head = sheet.rows.first().map(|r| r.iter().map(|c| c.trim()).collect::<Vec<_>>()).unwrap_or_default();
    let find = |name: &str| head.iter().position(|c| *c == name).ok_or_else(|| anyhow::anyhow!("damodaran: column '{name}' missing from ERPbymonth.xlsx (columns: {head:?})"));
    let (date_col, value_col) = (find("Start of month")?, find(column)?);
    let mut pts = vec![];
    for r in &sheet.rows[1..] {
        let cell = |i: usize| r.get(i).and_then(|c| c.trim().parse::<f64>().ok());
        let (Some(serial), Some(v)) = (cell(date_col), cell(value_col)) else { continue };
        let d = crate::xlsx::date(serial, sheet.date1904).ok_or_else(|| anyhow::anyhow!("damodaran: bad date serial {serial}"))?;
        pts.push(MetricPoint { timestamp: day_ms(d), value: v * 100.0 });
    }
    if pts.is_empty() {
        bail!("damodaran: no values in column '{column}'");
    }
    Ok(pts)
}

/// The workbook, downloaded at most once a day.
async fn series(symbol: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    if !symbol.eq_ignore_ascii_case("ERP") {
        bail!("damodaran: unknown series '{symbol}' (ERP)");
    }
    let dir = crate::config::home().join("cache").join("damodaran");
    let path = dir.join("ERPbymonth.xlsx");
    let bytes = match read_fresh(&path, 86_400) {
        Some(b) => b,
        None => {
            let r = client().get("https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx").send().await?;
            if !r.status().is_success() {
                bail!("damodaran: HTTP {} for ERPbymonth.xlsx", r.status().as_u16());
            }
            let b = r.bytes().await?.to_vec();
            let _ = std::fs::create_dir_all(&dir);
            let _ = std::fs::write(&path, &b);
            b
        }
    };
    parse(&crate::xlsx::sheet(&bytes, None)?, metric)
}

#[async_trait]
impl Provider for Damodaran {
    fn id(&self) -> &'static str {
        "damodaran"
    }
    fn describe(&self) -> &'static str {
        "Damodaran (NYU Stern): implied equity risk premium of the S&P 500, monthly"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["expected_return"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["implied ERP from trailing 12m cash yield, estimated at the start of each month".into()]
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
        const LIST: &[(&str, &str)] = &[
            ("ERP", "implied equity risk premium of the S&P 500 (Damodaran), monthly, %"),
            ("ERP#expected_return", "implied expected return on US stocks (Damodaran), monthly, %"),
        ];
        Ok(list_static("damodaran", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_columns_by_name() {
        let row = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<String>>();
        let sheet = crate::xlsx::Sheet {
            rows: vec![row(&["Start of month", "S&P 500", "ERP (T12m)", "Expected Return"]), row(&["44895", "7345", "3.9699999999999999E-2", "8.929999999999999E-2"]), row(&["", "", "", ""])],
            date1904: true,
        };
        let p = parse(&sheet, None).unwrap();
        assert_eq!(p.len(), 1);
        assert_eq!(p[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 12, 1).unwrap()));
        assert!((p[0].value - 3.97).abs() < 1e-9);
        assert!((parse(&sheet, Some("expected_return")).unwrap()[0].value - 8.93).abs() < 1e-9);
        assert!(parse(&crate::xlsx::Sheet { rows: vec![row(&["Date", "ERP"])], date1904: true }, None).is_err());
    }
}
