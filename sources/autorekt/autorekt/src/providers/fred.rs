//! FRED (St. Louis Fed) economic data via the keyless CSV endpoint. Ids are FRED series ids:
//! `fred:DGS10`, `fred:BAMLH0A0HYM2` (HY OAS), `fred:SOFR`, `fred:WALCL`, `fred:RRPONTSYD`...
//! Values are daily or lower frequency, published with a lag. Each series' frequency and the date
//! FRED last updated it come from FRED's chart metadata, cached for half a day; they set the
//! note shown with the value and the age at which the value counts as late.

use super::*;
use crate::http::get_text;
use chrono::NaiveDate;
use serde_json::Value;

pub struct Fred;

async fn csv(series: &str, start_ms: i64) -> Result<Vec<MetricPoint>> {
    let cosd = chrono::DateTime::from_timestamp_millis(start_ms).unwrap_or_default().format("%Y-%m-%d");
    let url = format!("https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={cosd}");
    let text = get_text(&url).await?;
    let mut out = Vec::new();
    for line in text.lines().skip(1) {
        let mut it = line.split(',');
        let (Some(d), Some(v)) = (it.next(), it.next()) else { continue };
        let Ok(v) = v.trim().parse::<f64>() else { continue };
        let Ok(date) = chrono::NaiveDate::parse_from_str(d.trim(), "%Y-%m-%d") else { continue };
        let ts = date.and_hms_opt(0, 0, 0).unwrap().and_utc().timestamp_millis();
        out.push(MetricPoint { timestamp: ts, value: v });
    }
    if out.is_empty() && text.contains("<html") {
        bail!("fred: series '{series}' not found");
    }
    Ok(out)
}

/// What FRED says about a series: its frequency ("Weekly, Ending Monday" and the short code
/// "W"), the date it last updated the series, and the date of the latest observation then.
#[derive(Debug, PartialEq)]
pub struct Meta {
    pub frequency: String,
    pub code: String,
    pub updated: NaiveDate,
    pub latest: NaiveDate,
}

fn parse_meta(text: &str) -> Result<Meta> {
    let v: Value = serde_json::from_str(text)?;
    let s = &v["chart_series"][0];
    let o = &s["series_objects"]["a"];
    let day = |x: &Value| x.as_str().and_then(|t| NaiveDate::parse_from_str(t.get(..10)?, "%Y-%m-%d").ok());
    let (Some(frequency), Some(code), Some(updated), Some(latest)) = (s["fq"].as_str(), o["frequency_short"].as_str(), day(&o["last_updated"]), day(&o["max_obs_start_date"])) else {
        bail!("fred: unexpected series metadata");
    };
    Ok(Meta { frequency: frequency.into(), code: code.into(), updated, latest })
}

fn meta_name(series: &str) -> String {
    format!("fred/{}.json", series.to_uppercase())
}

async fn meta(series: &str) -> Result<Meta> {
    let url = format!("https://fred.stlouisfed.org/graph/api/series/?id={series}");
    parse_meta(&cached_text(&meta_name(series), 12 * 3600, &url).await?).map_err(|e| anyhow::anyhow!("{e} for {series}"))
}

/// The metadata fetched last, read from disk: for notes and freshness, which do not fetch.
fn stored_meta(series: &str) -> Option<Meta> {
    parse_meta(&std::fs::read_to_string(crate::config::home().join("cache").join(meta_name(series))).ok()?).ok()
}

fn period_days(code: &str) -> Result<i64> {
    Ok(match code {
        "D" => 1,
        "W" => 7,
        "BW" => 14,
        "M" => 31,
        "Q" => 92,
        "SA" => 183,
        "A" => 366,
        _ => bail!("fred: unknown frequency code '{code}'"),
    })
}

/// Age in days beyond which the latest value is late: the lag the last release had, plus the
/// time to the next release, plus a margin. A release more than two periods behind its latest
/// observation is a batch (weekly money stock data come out monthly): the next one is a month off.
fn late_after_days(m: &Meta) -> Result<i64> {
    let period = period_days(&m.code)?;
    let lag = (m.updated - m.latest).num_days().max(0);
    let next = if lag > 2 * period + 4 { period.max(31) } else { period };
    Ok(lag + next + (next / 10).max(4))
}

/// Late-after age in ms for a series whose metadata has been fetched.
pub fn late_after_ms(series: &str) -> Option<i64> {
    stored_meta(series).and_then(|m| late_after_days(&m).ok()).map(|d| d * DAY_MS)
}

#[async_trait]
impl Provider for Fred {
    fn id(&self) -> &'static str {
        "fred"
    }
    fn describe(&self) -> &'static str {
        "FRED economic data (rates, spreads, Fed balance sheet, liquidity; daily or slower)"
    }
    fn notes(&self, symbol: &str) -> Vec<String> {
        match stored_meta(symbol) {
            Some(m) => vec![format!("{}, FRED updated {}", m.frequency.to_lowercase(), m.updated)],
            None => vec!["published with lag".into()],
        }
    }

    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        let tf = if tf.secs < 86400 { Timeframe::D1 } else { tf };
        // Weekly/monthly series are sparse: look back far enough to get `limit` points.
        let start = range.start.unwrap_or_else(|| range.end_ms() - tf.ms() * range.limit as i64 * 8);
        let (pts, m) = tokio::try_join!(csv(symbol, start), meta(symbol))?;
        period_days(&m.code)?;
        let mut bars: Vec<Bar> = pts.into_iter().map(|p| Bar::point(p.timestamp, p.value)).collect();
        if tf.secs > 86400 {
            bars = resample(&bars, tf);
        }
        Ok(finish(bars, range))
    }

    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        // Quarterly series can be eight months behind: look back far enough for two points.
        let (pts, m) = tokio::try_join!(csv(symbol, now_ms() - 800 * DAY_MS), meta(symbol))?;
        period_days(&m.code)?;
        let last = pts.last().ok_or_else(|| anyhow::anyhow!("fred: no recent data for {symbol}"))?;
        let prev = pts.len().checked_sub(2).map(|i| pts[i].value);
        let date = chrono::DateTime::from_timestamp_millis(last.timestamp).unwrap_or_default().format("%Y-%m-%d");
        Ok(Ticker { symbol: symbol.into(), timestamp: last.timestamp, last: last.value, open: prev, notes: vec![format!("as of {date}")], ..Default::default() })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn meta(code: &str, updated: &str, latest: &str) -> Meta {
        let d = |s: &str| NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap();
        Meta { frequency: String::new(), code: code.into(), updated: d(updated), latest: d(latest) }
    }

    #[test]
    fn reads_chart_metadata() {
        let text = r#"{"chart_series":[{"fq":"Weekly, Ending Monday","series_objects":{"a":{"frequency_short":"W","last_updated":"2026-11-24 12:01:34-06","max_obs_start_date":"2026-11-02"}}}]}"#;
        assert_eq!(parse_meta(text).unwrap(), Meta { frequency: "Weekly, Ending Monday".into(), ..meta("W", "2026-11-24", "2026-11-02") });
        assert!(parse_meta("{}").is_err());
    }

    #[test]
    fn late_after_follows_frequency_and_release_lag() {
        // H.4.1: weekly, released the next day.
        assert_eq!(late_after_days(&meta("W", "2026-11-26", "2026-11-25")).unwrap(), 12);
        // H.8: weekly, released nine days on.
        assert_eq!(late_after_days(&meta("W", "2026-11-27", "2026-11-18")).unwrap(), 20);
        // H.6: weekly observations released once a month.
        assert_eq!(late_after_days(&meta("W", "2026-11-24", "2026-11-02")).unwrap(), 57);
        // Z.1: quarterly, stamped at the quarter's start.
        assert_eq!(late_after_days(&meta("Q", "2026-09-11", "2026-04-01")).unwrap(), 163 + 92 + 9);
        assert_eq!(late_after_days(&meta("D", "2026-12-03", "2026-12-02")).unwrap(), 6);
        assert!(late_after_days(&meta("X", "2026-12-03", "2026-12-02")).is_err());
    }
}
