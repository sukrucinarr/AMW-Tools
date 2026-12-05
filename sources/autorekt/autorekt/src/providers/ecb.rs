//! European Central Bank data portal (official). `ecb:ESTR` is the euro short-term rate, and
//! `ecb:EA10Y` (also EA2Y EA5Y EA30Y) the euro-area AAA government yield curve spot rate, both in
//! percent, daily. `ecb:USD_OP` is the dollars the ECB lent to euro-area banks in its USD
//! liquidity operations (funded by the Fed swap line), USD mn allotted per allotment date, with
//! `#bidders` (number of banks bidding) and `#rate` (amount-weighted rate, %); from the ECB's
//! open market operations file, fetched once a day.

use super::*;
use crate::http::get_text;
use std::collections::BTreeMap;

pub struct Ecb;

const LIST: &[(&str, &str)] = &[
    ("ESTR", "euro short-term rate (ESTR), %"),
    ("EA2Y", "euro area AAA government yield 2y, %"),
    ("EA5Y", "euro area AAA government yield 5y, %"),
    ("EA10Y", "euro area AAA government yield 10y, %"),
    ("EA30Y", "euro area AAA government yield 30y, %"),
    ("USD_OP", "ECB US dollar liquidity operations (Fed swap line funded), allotted USD mn per operation; #bidders #rate"),
];

/// Allotment date → (USD mn allotted, bidders, amount × rate), from the ECB's tenders file.
type Ops = BTreeMap<chrono::NaiveDate, (f64, f64, f64)>;

fn parse_usd_ops(zip_bytes: &[u8]) -> Result<Ops> {
    let mut z = zip::ZipArchive::new(std::io::Cursor::new(zip_bytes))?;
    let mut rd = csv::Reader::from_reader(z.by_index(0)?);
    let h = rd.byte_headers()?.clone();
    let col = |n: &str| h.iter().position(|c| c == n.as_bytes()).ok_or_else(|| anyhow::anyhow!("ecb: column '{n}' missing from the tenders file"));
    let (ccy, cancel, day, amount, bidders) = (col("t_operation_currency")?, col("t_is_canceled")?, col("t_allot_dt")?, col("t_alloted_amount")?, col("t_number_of_bidders")?);
    let rates = [col("t_fixed_rate")?, col("t_weighted_average_rate")?, col("t_marginal_rate")?];
    let mut out = Ops::new();
    for rec in rd.byte_records() {
        let r = rec?;
        let f = |i: usize| std::str::from_utf8(&r[i]).unwrap_or("").trim().to_string();
        if f(ccy) != "USD" || f(cancel) == "1" {
            continue;
        }
        let d = chrono::NaiveDate::parse_from_str(f(day).get(..10).unwrap_or(""), "%Y-%m-%d").map_err(|e| anyhow::anyhow!("ecb: bad allotment date '{}': {e}", f(day)))?;
        let a: f64 = f(amount).parse().map_err(|e| anyhow::anyhow!("ecb: bad allotted amount '{}': {e}", f(amount)))?;
        let rate: f64 = rates.iter().find_map(|i| f(*i).parse().ok()).unwrap_or(f64::NAN);
        let e = out.entry(d).or_default();
        *e = (e.0 + a, e.1 + f(bidders).parse::<f64>().unwrap_or(f64::NAN), e.2 + a * rate);
    }
    Ok(out)
}

async fn usd_ops(metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    if let Some(m) = metric.filter(|m| !matches!(*m, "bidders" | "rate")) {
        bail!("ecb: unknown metric '{m}' for USD_OP (supported: bidders, rate)");
    }
    let bytes = cached_get("ecb/tops.zip", 86400, "https://www.ecb.europa.eu/mopo/implement/omo/html/tops.zip").await?;
    let ops = tokio::task::spawn_blocking(move || parse_usd_ops(&bytes)).await??;
    Ok(ops
        .into_iter()
        .map(|(d, (a, b, ar))| MetricPoint { timestamp: day_ms(d), value: match metric { Some("bidders") => b, Some(_) => ar / a, None => a } })
        .filter(|p| p.timestamp >= start && p.value.is_finite())
        .collect())
}

async fn series(symbol: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let key = match s.as_str() {
        "USD_OP" => return usd_ops(None, start).await,
        "ESTR" => "EST/B.EU000A2X2A25.WT".to_string(),
        "EA2Y" | "EA5Y" | "EA10Y" | "EA30Y" => format!("YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_{}", &s[2..]),
        _ => bail!("ecb: unknown series '{symbol}' (ESTR, EA2Y, EA5Y, EA10Y, EA30Y, USD_OP)"),
    };
    let from = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().format("%Y-%m-%d");
    let text = get_text(&format!("https://data-api.ecb.europa.eu/service/data/{key}?startPeriod={from}&format=csvdata")).await?;
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let head = rd.headers()?.clone();
    let (Some(ti), Some(vi)) = (head.iter().position(|c| c == "TIME_PERIOD"), head.iter().position(|c| c == "OBS_VALUE")) else {
        bail!("ecb: unexpected response for {s}");
    };
    Ok(rd
        .records()
        .filter_map(|r| {
            let r = r.ok()?;
            Some(MetricPoint { timestamp: day_ms(chrono::NaiveDate::parse_from_str(r.get(ti)?, "%Y-%m-%d").ok()?), value: r.get(vi)?.parse().ok()? })
        })
        .collect())
}

/// Dollar operations are weekly: look back by weeks, not days.
fn start(symbol: &str, tf: Timeframe, range: Range) -> i64 {
    match symbol.eq_ignore_ascii_case("USD_OP") {
        true => range.start.unwrap_or_else(|| range.end_ms() - range.limit as i64 * 7 * DAY_MS),
        false => lookback(tf, range),
    }
}

#[async_trait]
impl Provider for Ecb {
    fn id(&self) -> &'static str {
        "ecb"
    }
    fn describe(&self) -> &'static str {
        "European Central Bank: euro short-term rate (ESTR), the euro-area AAA government yield curve, and its US dollar operations"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["bidders", "rate"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("USD_OP") { "one point per operation (weekly), same day".into() } else { "daily, published next morning".into() }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, start(symbol, tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let usd = symbol.eq_ignore_ascii_case("USD_OP");
        point_ticker(symbol, series(symbol, now_ms() - if usd { 60 } else { 14 } * DAY_MS).await?, if usd { "" } else { "%" })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        if !symbol.eq_ignore_ascii_case("USD_OP") {
            bail!("ecb: {symbol} has no metrics (USD_OP has #bidders, #rate)");
        }
        Ok(finish_metric(usd_ops(Some(metric), start(symbol, tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("ecb", LIST, filter))
    }
}
