//! Bloomberg SEF end-of-day swap data (public, one record per instrument and trade day), a short
//! list of its instruments, over the last year. Each value is the day's last trade on the
//! platform, in percent; `#volume` is the day's traded notional in USD mn. A day without a trade
//! has no value, so thin instruments have gaps.
//!
//! Meeting-date OIS forwards: `bsef:FED1` is the overnight rate priced from the next FOMC meeting
//! to the one after it (fed funds OIS), `FED2` from the second, `FED3` from the third; likewise
//! `ECB1`-`ECB3` (ESTR), `BOE1`-`BOE3` (SONIA, MPC meetings), `BOJ1`-`BOJ2` (TONA), `BOC1`
//! (CORRA). The meeting they start at rolls forward after each meeting. Outright OIS swap rates:
//! `bsef:SOFR10Y` (2Y 5Y 10Y 30Y), `ESTR`, `SONIA`, `TONA` (2Y 5Y 10Y). Basis swap:
//! `bsef:SOFRFF2Y`, the spread in bp on the SOFR leg against fed funds.

use super::*;
use crate::http::{num, post_json};
use chrono::NaiveDate;
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub struct Bsef;

/// id, instrument name on the platform, note.
const LIST: &[(&str, &str, &str)] = &[
    ("FED1", "OIS FWD 1ST FED", "meeting-date forward: fed funds OIS rate from the next FOMC meeting to the one after, %"),
    ("FED2", "OIS FWD 2ND FED", "meeting-date forward: fed funds OIS rate from the 2nd FOMC meeting ahead, %"),
    ("FED3", "OIS FWD 3RD FED", "meeting-date forward: fed funds OIS rate from the 3rd FOMC meeting ahead, %"),
    ("ECB1", "ESTR FWD 1ST ECB", "meeting-date forward: ESTR OIS rate from the next ECB meeting to the one after, %"),
    ("ECB2", "ESTR FWD 2ND ECB", "meeting-date forward: ESTR OIS rate from the 2nd ECB meeting ahead, %"),
    ("ECB3", "ESTR FWD 3RD ECB", "meeting-date forward: ESTR OIS rate from the 3rd ECB meeting ahead, %"),
    ("BOE1", "SONIA FWD 1ST MPC", "meeting-date forward: SONIA OIS rate from the next Bank of England MPC meeting to the one after, %"),
    ("BOE2", "SONIA FWD 2ND MPC", "meeting-date forward: SONIA OIS rate from the 2nd BoE MPC meeting ahead, %"),
    ("BOE3", "SONIA FWD 3RD MPC", "meeting-date forward: SONIA OIS rate from the 3rd BoE MPC meeting ahead, %"),
    ("BOJ1", "OIS FWD 1ST BOJ", "meeting-date forward: TONA OIS rate from the next Bank of Japan meeting to the one after, %, trades a few days a month"),
    ("BOJ2", "OIS FWD 2ND BOJ", "meeting-date forward: TONA OIS rate from the 2nd BoJ meeting ahead, %, trades rarely"),
    ("BOC1", "CAD SWAP FORWARD OIS 1ST BOC", "meeting-date forward: CORRA OIS rate from the next Bank of Canada meeting to the one after, %"),
    ("SOFR2Y", "USD SWAP VS SOFR 2Y", "USD SOFR OIS swap rate 2y, %, last trade on Bloomberg SEF"),
    ("SOFR5Y", "USD SWAP VS SOFR 5Y", "USD SOFR OIS swap rate 5y, %"),
    ("SOFR10Y", "USD SWAP VS SOFR 10Y", "USD SOFR OIS swap rate 10y, %"),
    ("SOFR30Y", "USD SWAP VS SOFR 30Y", "USD SOFR OIS swap rate 30y, %"),
    ("ESTR2Y", "EUR SWAP VS ESTR 2Y", "EUR ESTR (EuroSTR) OIS swap rate 2y, %"),
    ("ESTR5Y", "EUR SWAP VS ESTR 5Y", "EUR ESTR (EuroSTR) OIS swap rate 5y, %"),
    ("ESTR10Y", "EUR SWAP VS ESTR 10Y", "EUR ESTR (EuroSTR) OIS swap rate 10y, %"),
    ("SONIA2Y", "GBP SWAP VS SON 2YR", "GBP SONIA OIS swap rate 2y, %"),
    ("SONIA5Y", "GBP SWAP VS SON 5YR", "GBP SONIA OIS swap rate 5y, %"),
    ("SONIA10Y", "GBP SWAP VS SON 10YR", "GBP SONIA OIS swap rate 10y, %"),
    ("TONA2Y", "JPY OIS SWAP 2YR", "JPY TONA OIS swap rate 2y, %, trades a few days a week"),
    ("TONA5Y", "JPY OIS SWAP 5YR", "JPY TONA OIS swap rate 5y, %, trades a few days a week"),
    ("TONA10Y", "JPY OIS SWAP 10YR", "JPY TONA OIS swap rate 10y, %, trades a few days a month"),
    ("SOFRFF2Y", "USD SOFR VS FF 2Y", "SOFR vs fed funds basis swap 2y: bp on the SOFR leg, negative = SOFR expected above fed funds; trades a few times a month"),
];

/// Days asked for in one request: the service refuses large responses.
const SPAN_DAYS: i64 = 14;
/// History read: a year takes about 27 requests the first time, each day kept on disk after.
const MAX_DAYS: i64 = 370;

/// id → (last trade %, traded notional USD mn) of one trade day.
type Day = BTreeMap<String, (f64, f64)>;

/// The listed instruments in a service response, by trade day.
fn parse(v: &Value) -> Result<BTreeMap<NaiveDate, Day>> {
    let resp = &v["response"]["getBsefEodIrsDataResponse"];
    // Days without records come without the list; a single record comes without the array.
    let rows = match &resp["BsefEodData"] {
        Value::Array(a) => a.clone(),
        Value::Object(_) => vec![resp["BsefEodData"].clone()],
        Value::Null if resp.is_object() => vec![],
        _ => {
            let snippet: String = v.to_string().chars().take(200).collect();
            bail!("bsef: unexpected response: {snippet}");
        }
    };
    let mut out: BTreeMap<NaiveDate, Day> = BTreeMap::new();
    for r in &rows {
        let name = r["security"].as_str().unwrap_or("").to_uppercase();
        let Some((id, _, _)) = LIST.iter().find(|(_, s, _)| *s == name) else { continue };
        let date = r["tradeDate"].as_str().and_then(|s| NaiveDate::parse_from_str(s.get(..10)?, "%Y-%m-%d").ok());
        let (Some(d), Some(close), Some(usd)) = (date, num(&r["priceClose"]), num(&r["totalVolumeUsd"])) else {
            bail!("bsef: unreadable record for {name}: {r}");
        };
        out.entry(d).or_default().insert(id.to_string(), (close, usd / 1e6));
    }
    Ok(out)
}

async fn fetch(a: NaiveDate, b: NaiveDate) -> Result<BTreeMap<NaiveDate, Day>> {
    let day = |d: NaiveDate| format!("{}T00:00:00.000000Z", d.format("%Y-%m-%d"));
    let body = json!({"Request": {"getBsefEodIrsDataRequest": {"tradeDays": {"startDay": day(a), "endDay": day(b)}}}});
    parse(&post_json("https://data.bloombergsef.com/bas/blotdatasvc", &body).await?)
}

fn entry(symbol: &str) -> Result<&'static (&'static str, &'static str, &'static str)> {
    let s = symbol.to_uppercase();
    LIST.iter().find(|(id, _, _)| *id == s).ok_or_else(|| {
        anyhow::anyhow!("bsef: unknown series '{symbol}' ({})", LIST.iter().map(|x| x.0).collect::<Vec<_>>().join(", "))
    })
}

async fn series(symbol: &str, metric: Option<&str>, start: i64, end: i64) -> Result<Vec<MetricPoint>> {
    let (id, _, _) = entry(symbol)?;
    if let Some(m) = metric.filter(|m| *m != "volume") {
        bail!("bsef: unknown metric '{m}' (supported: volume)");
    }
    let (first, last) = days::span(start, end);
    let first = first.max(chrono::Utc::now().date_naive() - chrono::Duration::days(MAX_DAYS));
    let got = days::cached("bsef", first, last, SPAN_DAYS, fetch).await?;
    let pts: Vec<MetricPoint> = got
        .iter()
        .filter_map(|(d, v)| v.get(*id).map(|(close, usd)| MetricPoint { timestamp: day_ms(*d), value: if metric.is_some() { *usd } else { *close } }))
        .collect();
    if pts.is_empty() {
        bail!("bsef: no {id} trades between {first} and {last}");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for Bsef {
    fn id(&self) -> &'static str {
        "bsef"
    }
    fn describe(&self) -> &'static str {
        "Bloomberg SEF daily swap trades: meeting-date OIS forwards (Fed, ECB, BoE, BoJ, BoC), OIS swap rates, SOFR-fed funds basis"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["volume"]
    }
    fn notes(&self, symbol: &str) -> Vec<String> {
        let mut v = vec!["last trade of the day on Bloomberg SEF, previous business day".to_string()];
        if let Ok((id, _, note)) = entry(symbol) {
            if id.starts_with("FED") || id.starts_with("ECB") || id.starts_with("BOE") || id.starts_with("BOJ") || id.starts_with("BOC") {
                v.push("rolls to the following meeting once a meeting has passed".into());
            }
            if note.contains("trades") {
                v.push("thin: days without a trade are missing".into());
            }
        }
        v
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, lookback(tf, range), range.end_ms()).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let unit = if entry(symbol)?.0 == "SOFRFF2Y" { "bp" } else { "%" };
        point_ticker(symbol, series(symbol, None, now_ms() - 13 * DAY_MS, now_ms()).await?, unit)
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), lookback(tf, range), range.end_ms()).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let items: Vec<(&str, &str)> = LIST.iter().map(|(id, _, note)| (*id, *note)).collect();
        Ok(list_static("bsef", &items, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_listed_instruments_by_day() {
        let v: Value = serde_json::from_str(
            r#"{"response":{"getBsefEodIrsDataResponse":{"BsefEodData":[
            {"tradeDate":"2026-12-02T00:00:00.000000+00:00","security":"OIS FWD 1ST FED","priceClose":"4.15979","totalVolumeUsd":"1902500000"},
            {"tradeDate":"2026-12-02T00:00:00.000000+00:00","security":"ESTR FWD 2nd ECB","priceClose":"2.75234","totalVolumeUsd":"8.1e+08"},
            {"tradeDate":"2026-12-02T00:00:00.000000+00:00","security":"USD SWAP VS SOFR 03/17/29","priceClose":"728618","totalVolumeUsd":"467200000"}]}}}"#,
        )
        .unwrap();
        let days = parse(&v).unwrap();
        let d = &days[&NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()];
        assert_eq!(d.len(), 2);
        assert_eq!(d["FED1"], (4.15979, 1902.5));
        assert_eq!(d["ECB2"].0, 2.75234);
    }

    #[test]
    fn reads_empty_days_and_refuses_an_unknown_shape() {
        let empty = serde_json::json!({"response": {"getBsefEodIrsDataResponse": {"aggregateBlockTradeVolumeUsd": "0"}}});
        assert!(parse(&empty).unwrap().is_empty());
        assert!(parse(&serde_json::json!({"error": "Max payload size exceeded"})).is_err());
    }
}
