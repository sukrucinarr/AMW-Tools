//! Office of Financial Research short-term funding monitor (keyless). `ofr:MMF_TOTAL` is US
//! money market fund investments in total, $bn, month-end, published about two weeks after the
//! month ends; its breakdown: `#treasuries` (Treasury securities), `#repo` (all repo lending),
//! `#fed_repo` (repo with the Fed, i.e. the reverse repo facility), `#ficc_repo` (repo cleared
//! through FICC, incl. sponsored), `#agencies`, `#bank` (bank-related assets: CDs, CP) in $bn,
//! and `#repo_yield` (median repo yield, %).

use super::*;
use serde_json::Value;

pub struct Ofr;

/// Metric → OFR mnemonic; the base series first.
const MNEMONICS: &[(&str, &str)] = &[
    ("", "MMF-MMF_TOT-M"),
    ("treasuries", "MMF-MMF_T_TOT-M"),
    ("repo", "MMF-MMF_RP_TOT-M"),
    ("fed_repo", "MMF-MMF_RP_wFR-M"),
    ("ficc_repo", "MMF-MMF_RP_wFICC-M"),
    ("agencies", "MMF-MMF_AG_TOT-M"),
    ("bank", "MMF-MMF_BRA_TOT-M"),
    ("repo_yield", "MMF-MY_MMF_RP_TOT-M"),
];

const LIST: &[(&str, &str)] = &[(
    "MMF_TOTAL",
    "money market fund assets (MMF holdings), monthly, $bn; #treasuries #repo #fed_repo (reverse repo with the Fed) #ficc_repo #agencies #bank #repo_yield",
)];

/// One series from a `multifull` response; dollar amounts in $bn, yields as given (%).
fn parse(v: &Value, mnemonic: &str) -> Result<Vec<MetricPoint>> {
    let s = v[mnemonic]["timeseries"]["aggregation"].as_array().ok_or_else(|| anyhow::anyhow!("ofr: series {mnemonic} missing from the response"))?;
    let scale = if mnemonic.contains("-MY_") { 1.0 } else { 1e-9 };
    s.iter()
        .map(|p| {
            let d = p[0].as_str().and_then(|d| chrono::NaiveDate::parse_from_str(d, "%Y-%m-%d").ok()).ok_or_else(|| anyhow::anyhow!("ofr: bad date in {mnemonic}: {}", p[0]))?;
            Ok(MetricPoint { timestamp: day_ms(d), value: p[1].as_f64().ok_or_else(|| anyhow::anyhow!("ofr: bad value in {mnemonic}: {}", p[1]))? * scale })
        })
        .collect()
}

async fn series(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    if !symbol.eq_ignore_ascii_case("MMF_TOTAL") {
        bail!("ofr: unknown series '{symbol}' (MMF_TOTAL)");
    }
    let m = metric.unwrap_or("");
    let Some((_, mnemonic)) = MNEMONICS.iter().find(|(k, _)| *k == m) else {
        bail!("ofr: unknown metric '{m}' (supported: {})", MNEMONICS[1..].iter().map(|(k, _)| *k).collect::<Vec<_>>().join(", "));
    };
    // Every series in one request, cached for half a day: the data change once a month.
    let all: Vec<&str> = MNEMONICS.iter().map(|(_, n)| *n).collect();
    let url = format!("https://data.financialresearch.gov/v1/series/multifull?mnemonics={}", all.join(","));
    let v: Value = serde_json::from_str(&cached_text("ofr/mmf.json", 12 * 3600, &url).await?)?;
    Ok(parse(&v, mnemonic)?.into_iter().filter(|p| p.timestamp >= start).collect())
}

/// Monthly data: look back by months.
fn start(range: Range) -> i64 {
    range.start.unwrap_or_else(|| range.end_ms() - range.limit as i64 * 31 * DAY_MS)
}

#[async_trait]
impl Provider for Ofr {
    fn id(&self) -> &'static str {
        "ofr"
    }
    fn describe(&self) -> &'static str {
        "Office of Financial Research: money market fund assets and their repo and Treasury holdings, monthly"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["treasuries", "repo", "fed_repo", "ficc_repo", "agencies", "bank", "repo_yield"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["monthly, month-end, about two weeks after the month ends".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, start(range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, now_ms() - 120 * DAY_MS).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), start(range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("ofr", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scales_amounts_to_billions() {
        let v: Value = serde_json::from_str(r#"{"MMF-MMF_TOT-M":{"timeseries":{"aggregation":[["2026-10-31",8473378242355.38]]}},"MMF-MY_MMF_RP_TOT-M":{"timeseries":{"aggregation":[["2026-10-31",4.12]]}}}"#).unwrap();
        let p = parse(&v, "MMF-MMF_TOT-M").unwrap();
        assert!((p[0].value - 8473.37824235538).abs() < 1e-6);
        assert_eq!(parse(&v, "MMF-MY_MMF_RP_TOT-M").unwrap()[0].value, 4.12);
        assert!(parse(&v, "MMF-MMF_T_TOT-M").is_err());
    }
}
