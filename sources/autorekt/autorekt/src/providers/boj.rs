//! Bank of Japan time-series statistics API (official, keyless; cite the Bank of Japan).
//! `boj:FXSWAP_VOLUME` is the daily turnover of USD/JPY FX swaps in the Tokyo market, $bn: a
//! volume, not a price; it shows how much dollar funding Japanese banks roll through swaps.
//! `boj:TONA` is the uncollateralized overnight call rate (TONA), daily average, %.

use super::*;
use crate::http::{get_json, num};
use serde_json::Value;

pub struct Boj;

const LIST: &[(&str, &str)] = &[
    ("FXSWAP_VOLUME", "USD/JPY FX swap turnover, Tokyo market, daily, $bn (dollar funding volume, not a price)"),
    ("TONA", "Tokyo overnight average rate (uncollateralized call rate, Japan OIS reference), daily, %"),
];

/// (database, series code, scale to the unit shown).
fn code(symbol: &str) -> Result<(&'static str, &'static str, f64)> {
    Ok(match symbol.to_uppercase().as_str() {
        "FXSWAP_VOLUME" => ("FM08", "FXERD07", 1e-3),
        "TONA" => ("FM01", "STRDCLUCON", 1.0),
        _ => bail!("boj: unknown series '{symbol}' (FXSWAP_VOLUME, TONA)"),
    })
}

/// Points from one getDataCode JSON response; days without a value are left out.
fn parse(v: &Value, scale: f64) -> Result<Vec<MetricPoint>> {
    if v["STATUS"].as_i64() != Some(200) {
        bail!("boj: {}", v["MESSAGE"].as_str().unwrap_or("unexpected response"));
    }
    if !v["NEXTPOSITION"].is_null() {
        bail!("boj: the response is paged; ask for a shorter range");
    }
    let s = &v["RESULTSET"][0]["VALUES"];
    let (Some(dates), Some(values)) = (s["SURVEY_DATES"].as_array(), s["VALUES"].as_array()) else { bail!("boj: unexpected response shape") };
    Ok(dates
        .iter()
        .zip(values)
        .filter_map(|(d, x)| {
            let d = chrono::NaiveDate::parse_from_str(&d.as_i64()?.to_string(), "%Y%m%d").ok()?;
            Some(MetricPoint { timestamp: day_ms(d), value: num(x)? * scale })
        })
        .collect())
}

async fn series(symbol: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let (db, code, scale) = code(symbol)?;
    let from = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().format("%Y%m");
    let v: Value = get_json(&format!("https://www.stat-search.boj.or.jp/api/v1/getDataCode?format=json&lang=en&db={db}&code={code}&startDate={from}")).await?;
    Ok(parse(&v, scale)?.into_iter().filter(|p| p.timestamp >= start).collect())
}

#[async_trait]
impl Provider for Boj {
    fn id(&self) -> &'static str {
        "boj"
    }
    fn describe(&self) -> &'static str {
        "Bank of Japan: USD/JPY FX swap turnover in Tokyo and the TONA overnight rate, daily"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("TONA") { "daily, next Tokyo business day".into() } else { "daily turnover, Tokyo business days, a few days behind".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, lookback(tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, now_ms() - 30 * DAY_MS).await?, if symbol.eq_ignore_ascii_case("TONA") { "%" } else { "" })
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("boj", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn skips_days_without_values() {
        let v: Value = serde_json::from_str(r#"{"STATUS":200,"NEXTPOSITION":null,"RESULTSET":[{"VALUES":{"SURVEY_DATES":[20261101,20261102,20261104],"VALUES":[null,67495,1.5]}}]}"#).unwrap();
        let p = parse(&v, 1e-3).unwrap();
        assert_eq!(p.len(), 2);
        assert_eq!(p[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 11, 2).unwrap()));
        assert!((p[0].value - 67.495).abs() < 1e-9);
    }
}
