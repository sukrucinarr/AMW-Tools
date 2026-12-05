//! Bank for International Settlements statistics (SDMX API, keyless). `bis:GLI_USD_NONBANK` is
//! global liquidity: US dollar credit (bank loans plus debt securities) to non-bank borrowers
//! outside the US, $bn, quarterly, stamped at quarter end, about five months behind; `#yoy` is
//! its year-on-year growth in %, `#loans` and `#bonds` the two parts in $bn. `bis:EER_USD` is
//! the broad nominal effective exchange rate index of the US dollar (64 economies), daily.

use super::*;
use crate::http::get_text;

pub struct Bis;

const BASE: &str = "https://stats.bis.org/api/v1/data";

const LIST: &[(&str, &str)] = &[
    ("GLI_USD_NONBANK", "global liquidity: USD credit to non-banks outside the US (offshore dollar loans and bonds), quarterly, $bn; #yoy #loans #bonds"),
    ("EER_USD", "US dollar broad nominal effective exchange rate index (trade-weighted dollar), daily"),
];

/// Columns of an SDMX CSV response by header name.
fn rows(text: &str, cols: &[&str]) -> Result<Vec<Vec<String>>> {
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let h = rd.headers()?.clone();
    let idx: Vec<usize> = cols.iter().map(|c| h.iter().position(|x| x == *c).ok_or_else(|| anyhow::anyhow!("bis: column '{c}' missing from the response"))).collect::<Result<_>>()?;
    rd.records().map(|r| Ok(idx.iter().map(|i| r.as_ref().map(|r| r[*i].to_string()).unwrap_or_default()).collect())).collect()
}

/// "2026-Q2" → the quarter's last day.
fn quarter_end(p: &str) -> Option<chrono::NaiveDate> {
    let (y, q) = p.split_once("-Q")?;
    let (y, q): (i32, u32) = (y.parse().ok()?, q.parse().ok()?);
    let first_of_next = if q == 4 { chrono::NaiveDate::from_ymd_opt(y + 1, 1, 1) } else { chrono::NaiveDate::from_ymd_opt(y, q * 3 + 1, 1) }?;
    first_of_next.pred_opt()
}

/// Global liquidity points for one metric from the CSV of every instrument and unit.
fn gli(text: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    // L_INSTR: B = loans and debt securities, G = loans, D = debt securities; UNIT_MEASURE 771 = year-on-year %.
    let (instr, lenders, unit) = match metric {
        None => ("B", "A", "USD"),
        Some("yoy") => ("B", "A", "771"),
        Some("loans") => ("G", "B", "USD"),
        Some("bonds") => ("D", "A", "USD"),
        Some(m) => bail!("bis: unknown metric '{m}' for GLI_USD_NONBANK (supported: yoy, loans, bonds)"),
    };
    let scale = if unit == "USD" { 1e-3 } else { 1.0 };
    let r = rows(text, &["BORROWERS_SECTOR", "LENDERS_SECTOR", "L_INSTR", "UNIT_MEASURE", "UNIT_MULT", "TIME_PERIOD", "OBS_VALUE"])?;
    r.iter()
        .filter(|x| x[0] == "N" && x[1] == lenders && x[2] == instr && x[3] == unit)
        .filter(|x| !x[6].is_empty() && x[6] != "NaN")
        .map(|x| {
            if unit == "USD" && x[4] != "6" {
                bail!("bis: global liquidity amounts in unexpected unit multiplier {}", x[4]);
            }
            let d = quarter_end(&x[5]).ok_or_else(|| anyhow::anyhow!("bis: bad period '{}'", x[5]))?;
            Ok(MetricPoint { timestamp: day_ms(d), value: x[6].parse::<f64>()? * scale })
        })
        .collect()
}

async fn series(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let pts = match symbol.to_uppercase().as_str() {
        "GLI_USD_NONBANK" => gli(&cached_text("bis/gli_usd.csv", 86400, &format!("{BASE}/WS_GLI/Q.USD.3P.N..I../all?startPeriod=2000-Q1&format=csv")).await?, metric)?,
        "EER_USD" if metric.is_none() => {
            let from = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().format("%Y-%m-%d");
            let r = rows(&get_text(&format!("{BASE}/WS_EER/D.N.B.US?startPeriod={from}&format=csv")).await?, &["TIME_PERIOD", "OBS_VALUE"])?;
            r.iter().filter_map(|x| Some(MetricPoint { timestamp: day_ms(chrono::NaiveDate::parse_from_str(&x[0], "%Y-%m-%d").ok()?), value: x[1].parse::<f64>().ok().filter(|v| v.is_finite())? })).collect()
        }
        "EER_USD" => bail!("bis: EER_USD has no metrics"),
        _ => bail!("bis: unknown series '{symbol}' (GLI_USD_NONBANK, EER_USD)"),
    };
    Ok(pts.into_iter().filter(|p| p.timestamp >= start).collect())
}

/// Quarterly data: look back by quarters.
fn start(symbol: &str, tf: Timeframe, range: Range) -> i64 {
    match symbol.eq_ignore_ascii_case("EER_USD") {
        true => lookback(tf, range),
        false => range.start.unwrap_or_else(|| range.end_ms() - range.limit as i64 * 92 * DAY_MS),
    }
}

#[async_trait]
impl Provider for Bis {
    fn id(&self) -> &'static str {
        "bis"
    }
    fn describe(&self) -> &'static str {
        "BIS: global liquidity (offshore US dollar credit, quarterly) and the dollar's broad effective exchange rate (daily)"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["yoy", "loans", "bonds"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("EER_USD") { "daily index, a few days behind".into() } else { "quarterly, quarter-end stock, about five months behind".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, start(symbol, tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, start(symbol, Timeframe::D1, Range::last(10))).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), start(symbol, tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("bis", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const GLI: &str = "FREQ,BORROWERS_SECTOR,LENDERS_SECTOR,L_INSTR,UNIT_MEASURE,UNIT_MULT,TIME_PERIOD,OBS_VALUE
Q,N,A,B,USD,6,2026-Q2,15132723.957
Q,N,A,B,771,0,2026-Q2,8.03
Q,N,A,D,USD,6,2026-Q2,8196443.279
Q,N,A,B,USD,6,2026-Q3,NaN
";

    #[test]
    fn reads_global_liquidity() {
        let p = gli(GLI, None).unwrap();
        assert_eq!(p.len(), 1);
        assert!((p[0].value - 15132.723957).abs() < 1e-6);
        assert_eq!(p[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 6, 30).unwrap()));
        assert!((gli(GLI, Some("yoy")).unwrap()[0].value - 8.03).abs() < 1e-9);
        assert!((gli(GLI, Some("bonds")).unwrap()[0].value - 8196.443279).abs() < 1e-6);
        assert_eq!(quarter_end("2026-Q4"), chrono::NaiveDate::from_ymd_opt(2026, 12, 31));
    }
}
