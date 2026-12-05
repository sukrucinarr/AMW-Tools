//! Japan Ministry of Finance foreign exchange intervention record, since April 1991:
//! `mofx:INTERVENTION` is the net yen bought on each intervention day, in 100 million yen
//! (positive = yen bought, dollars sold, to support the yen; negative = yen sold). Only days with
//! an intervention have a value. The daily detail is published once a quarter.
//!
//! The file is Shift-JIS, but the columns read here (year, month, day, amount, and the English
//! currency pair) are ASCII; the Japanese columns are skipped by position, so no decoding is
//! needed. Shift-JIS never uses the comma or quote byte inside a character, so the raw bytes
//! split into the same fields as the decoded text.

use super::*;
use std::collections::BTreeMap;

pub struct Mofx;

const URL: &str = "https://www.mof.go.jp/english/policy/international_policy/reference/feio/foreign_exchange_intervention_operations.csv";
const MONTHS: [&str; 12] = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/// Rows are `jp year, jp month, jp day, Year, Month, Day, amount, jp pair, English pair`; year
/// and month are left blank when unchanged from the row above. Quarter totals have no day.
fn parse(bytes: &[u8]) -> Result<Vec<MetricPoint>> {
    let mut rd = csv::ReaderBuilder::new().has_headers(false).flexible(true).from_reader(bytes);
    let (mut year, mut month) = (None, None);
    let mut by_day: BTreeMap<chrono::NaiveDate, f64> = BTreeMap::new();
    for r in rd.byte_records() {
        let r = r?;
        let field = |i: usize| std::str::from_utf8(r.get(i).unwrap_or(b"")).unwrap_or("").trim().to_string();
        let Ok(day) = field(5).parse::<u32>() else { continue };
        if let Ok(y) = field(3).parse::<i32>() {
            year = Some(y);
        }
        if let Some(m) = MONTHS.iter().position(|m| *m == field(4)) {
            month = Some(m as u32 + 1);
        }
        let pair = r.get(8).unwrap_or(b"");
        let has = |s: &[u8]| pair.windows(s.len()).any(|w| w == s);
        let sign = if has(b"Japanese yen (bought)") {
            1.0
        } else if has(b"Japanese yen (sold)") {
            -1.0
        } else {
            continue; // an operation without yen (dollars for marks, rupiah)
        };
        let (Some(y), Some(m)) = (year, month) else { bail!("mofx: intervention row before any year and month") };
        let date = chrono::NaiveDate::from_ymd_opt(y, m, day).ok_or_else(|| anyhow::anyhow!("mofx: bad date {y}-{m}-{day}"))?;
        let amount: f64 = field(6).replace(',', "").parse().map_err(|_| anyhow::anyhow!("mofx: unreadable amount on {date}"))?;
        *by_day.entry(date).or_default() += sign * amount;
    }
    if by_day.is_empty() {
        bail!("mofx: no interventions in the file");
    }
    Ok(by_day.into_iter().map(|(d, v)| MetricPoint { timestamp: day_ms(d), value: v }).collect())
}

async fn series(symbol: &str) -> Result<Vec<MetricPoint>> {
    if !symbol.eq_ignore_ascii_case("INTERVENTION") {
        bail!("mofx: unknown series '{symbol}' (INTERVENTION)");
    }
    parse(&cached_get("mofx/interventions.csv", 24 * 3600, URL).await?)
}

#[async_trait]
impl Provider for Mofx {
    fn id(&self) -> &'static str {
        "mofx"
    }
    fn describe(&self) -> &'static str {
        "Japan Ministry of Finance: yen intervention amounts by day"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["100 million yen, + = yen bought, only intervention days, published quarterly".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol).await?, "")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("mofx", &[("INTERVENTION", "Japan yen FX intervention, net yen bought per day, 100 million yen")], filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_daily_sums() {
        let mut f: Vec<u8> = b"\x8d\xe0\x96\xb1\x8f\xc8,,,,,,,,\n".to_vec();
        f.extend_from_slice(b"\x95\xbd,,,2001,Sep,24,\"1,172\",\x95\xc4,the US dollar (bought)\x81@ the Japanese yen (sold),,\n");
        f.extend_from_slice(b",,,,,24,215,\x95\xc4,the Euro (bought) \x81@the Japanese yen (sold),,\n");
        f.extend_from_slice(b"\x95\xbd,,,July - September 2001,,,\"1,387\",,,,\n");
        f.extend_from_slice(b"\x95\xbd,,,2026,Jul,30,\"79,756\",\x95\xc4,the US dollar (sold) the Japanese yen (bought),,\n");
        f.extend_from_slice(b",,,,Aug,3,\"18,714\",\x95\xc4,the US dollar (sold) the Japanese yen (bought),,\n");
        f.extend_from_slice(b",,,,,4,139,\x95\xc4,the US dollar (sold) the German mark (bought),,\n");
        let p = parse(&f).unwrap();
        let d = |y, m, day| day_ms(chrono::NaiveDate::from_ymd_opt(y, m, day).unwrap());
        assert_eq!(p.iter().map(|x| (x.timestamp, x.value)).collect::<Vec<_>>(), vec![(d(2001, 9, 24), -1387.0), (d(2026, 7, 30), 79756.0), (d(2026, 8, 3), 18714.0)]);
    }
}
