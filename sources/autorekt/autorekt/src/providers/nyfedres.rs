//! New York Fed research indicators, monthly. `nyfedres:GSCPI` is the Global Supply Chain
//! Pressure Index (standard deviations from its average; positive = supply chains more strained
//! than normal), latest vintage. `nyfedres:MCT` is Multivariate Core Trend inflation (persistent
//! PCE inflation, % y/y). `nyfedres:SCE_INFL_1Y` (also SCE_INFL_3Y, SCE_INFL_5Y) is the median
//! expected inflation rate, %, one, three or five years ahead, from the Survey of Consumer
//! Expectations.

use super::*;

pub struct NyfedRes;

const BASE: &str = "https://www.newyorkfed.org/medialibrary";

const LIST: &[(&str, &str)] = &[
    ("GSCPI", "Global Supply Chain Pressure Index, monthly, standard deviations (supply chain stress)"),
    ("MCT", "Multivariate Core Trend inflation, persistent PCE inflation, monthly, % y/y"),
    ("SCE_INFL_1Y", "consumer inflation expectations one year ahead, median, Survey of Consumer Expectations, monthly, %"),
    ("SCE_INFL_3Y", "consumer inflation expectations three years ahead, median, Survey of Consumer Expectations, monthly, %"),
    ("SCE_INFL_5Y", "consumer inflation expectations five years ahead, median, Survey of Consumer Expectations, monthly, %"),
];

fn point(date: chrono::NaiveDate, value: &str) -> Option<MetricPoint> {
    Some(MetricPoint { timestamp: day_ms(date), value: value.trim().parse().ok()? })
}

/// The GSCPI vintage matrix: one row per month (dated at month end), one column per vintage;
/// the last column is the latest estimate.
fn gscpi(text: &str) -> Vec<MetricPoint> {
    text.lines().skip(1).filter_map(|l| point(chrono::NaiveDate::parse_from_str(l.split(',').next()?, "%d-%b-%Y").ok()?, l.rsplit(',').next()?)).collect()
}

/// The MCT chart data: after four header rows, `,date,low,MCT,high,...` with the 68% band
/// around the estimate.
fn mct(text: &str) -> Result<Vec<MetricPoint>> {
    let mut out = Vec::new();
    for l in text.lines().skip(4) {
        let f: Vec<&str> = l.split(',').collect();
        let (Some(d), Some(lo), Some(mid), Some(hi)) = (f.get(1), f.get(2), f.get(3), f.get(4)) else { continue };
        let Ok(d) = chrono::NaiveDate::parse_from_str(d, "%Y-%m-%d") else { continue };
        let (Ok(lo), Ok(mid), Ok(hi)) = (lo.parse::<f64>(), mid.parse::<f64>(), hi.parse::<f64>()) else { continue };
        if !(lo <= mid && mid <= hi) {
            bail!("nyfedres: MCT columns are not low, estimate, high on {d}");
        }
        out.push(MetricPoint { timestamp: day_ms(d), value: mid });
    }
    Ok(out)
}

/// One column of the SCE "Inflation expectations" sheet, found by its header; rows are
/// dated YYYYMM.
fn sce(rows: &[Vec<String>], header: &str) -> Result<Vec<MetricPoint>> {
    let col = rows.iter().find_map(|r| r.iter().position(|c| c.trim() == header)).ok_or_else(|| anyhow::anyhow!("nyfedres: no '{header}' column in the SCE data"))?;
    Ok(rows
        .iter()
        .filter_map(|r| {
            let ym = r.first()?.trim();
            point(chrono::NaiveDate::from_ymd_opt(ym.get(..4)?.parse().ok()?, ym.get(4..)?.parse().ok()?, 1)?, r.get(col)?)
        })
        .collect())
}

async fn series(symbol: &str) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let text = |b: Vec<u8>| String::from_utf8_lossy(&b).trim_start_matches('\u{feff}').to_string();
    let pts = match s.as_str() {
        "GSCPI" => gscpi(&text(cached_get("nyfedres/gscpi.csv", 24 * 3600, &format!("{BASE}/research/interactives/data/gscpi/gscpi_interactive_data.csv")).await?)),
        "MCT" => mct(&text(cached_get("nyfedres/mct.csv", 24 * 3600, &format!("{BASE}/Research/Interactives/Data/mct/mct-chart-data.csv")).await?))?,
        "SCE_INFL_1Y" | "SCE_INFL_3Y" | "SCE_INFL_5Y" => {
            let header = match &s[9..] {
                "1Y" => "Median one-year ahead expected inflation rate",
                "3Y" => "Median three-year ahead expected inflation rate",
                _ => "Median five-year ahead expected inflation rate",
            };
            let body = cached_get("nyfedres/sce.xlsx", 24 * 3600, &format!("{BASE}/interactives/sce/sce/downloads/data/frbny-sce-data.xlsx")).await?;
            let rows = tokio::task::spawn_blocking(move || crate::xlsx::sheet(&body, Some("Inflation expectations")).map(|s| s.rows)).await??;
            sce(&rows, header)?
        }
        _ => bail!("nyfedres: unknown series '{symbol}' (GSCPI, MCT, SCE_INFL_1Y, SCE_INFL_3Y, SCE_INFL_5Y)"),
    };
    if pts.is_empty() {
        bail!("nyfedres: no {s} values in the file");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for NyfedRes {
    fn id(&self) -> &'static str {
        "nyfedres"
    }
    fn describe(&self) -> &'static str {
        "New York Fed research: supply chain pressure (GSCPI), core trend inflation (MCT), consumer inflation expectations (SCE), monthly"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("GSCPI") { "monthly, standard deviations from average".into() } else { "monthly, %".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol).await?, "")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("nyfedres", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(y: i32, m: u32, day: u32) -> i64 {
        day_ms(chrono::NaiveDate::from_ymd_opt(y, m, day).unwrap())
    }

    #[test]
    fn gscpi_latest_vintage() {
        let p = gscpi("Date,46296,46327\n30-Sep-2026,1.28,1.36\n31-Oct-2026,#N/A,1.26\n");
        assert_eq!(p.len(), 2);
        assert_eq!((p[1].timestamp, p[1].value), (d(2026, 10, 31), 1.26));
    }

    #[test]
    fn mct_estimate_is_the_middle_column() {
        let t = "a\nb\nc\ncolumn name,Date,MCT,MCT,MCT,MCT\n,2026-10-01,2.96,3.34,3.73,1.51\n";
        assert_eq!(mct(t).unwrap()[0].value, 3.34);
        assert!(mct("a\nb\nc\nd\n,2026-10-01,3.34,2.96,3.73,1.51\n").is_err());
    }

    #[test]
    fn sce_column_by_header() {
        let r = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let rows = vec![r(&["Inflation expectations"]), r(&["", "Median one-year ahead expected inflation rate", "Median three-year ahead expected inflation rate"]), r(&["202610", "3.914", "3.288"])];
        let p = sce(&rows, "Median three-year ahead expected inflation rate").unwrap();
        assert_eq!((p[0].timestamp, p[0].value), (d(2026, 10, 1), 3.288));
    }
}
