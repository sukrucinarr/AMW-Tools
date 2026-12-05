//! European Central Bank statistics from its data API. `ecbfx:USD` (also JPY, GBP, CHF, CNY and
//! the other reference currencies) is the euro foreign exchange reference rate, units of the
//! currency per euro, set each TARGET business day around 14:10 CET; `ecbfx:EER` is the euro's
//! nominal effective exchange rate against 40 trading partners (index, 1999 Q1 = 100; up =
//! stronger euro). `ecbspf:HICP_1Y` (also HICP_2Y, HICP_LT for five years ahead) is the ECB
//! Survey of Professional Forecasters' average point forecast of euro-area HICP inflation, %,
//! one per quarterly survey.

use super::*;
use crate::http::get_text;

pub struct EcbFx;
pub struct EcbSpf;

const CURRENCIES: &[&str] = &[
    "USD", "JPY", "GBP", "CHF", "CNY", "AUD", "CAD", "HKD", "SGD", "KRW", "INR", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY", "BRL", "MXN", "ZAR", "NZD", "ILS", "IDR", "MYR", "PHP", "THB", "ISK",
];

/// (TIME_PERIOD, OBS_VALUE) rows of one series from the data API's CSV.
fn rows(text: &str) -> Result<Vec<(String, f64)>> {
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let head = rd.headers()?.clone();
    let (Some(ti), Some(vi)) = (head.iter().position(|c| c == "TIME_PERIOD"), head.iter().position(|c| c == "OBS_VALUE")) else {
        bail!("ecb data API: unexpected response");
    };
    Ok(rd
        .records()
        .filter_map(|r| {
            let r = r.ok()?;
            Some((r.get(ti)?.to_string(), r.get(vi)?.parse().ok()?))
        })
        .collect())
}

async fn fetch(key: &str, start: &str) -> Result<Vec<(String, f64)>> {
    rows(&get_text(&format!("https://data-api.ecb.europa.eu/service/data/{key}?startPeriod={start}&format=csvdata")).await?)
}

async fn fx(symbol: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let key = match s.as_str() {
        "EER" => "EXR/D.E03.EUR.EN00.A".to_string(),
        c if CURRENCIES.contains(&c) => format!("EXR/D.{c}.EUR.SP00.A"),
        _ => bail!("ecbfx: unknown series '{symbol}' (EER, or a currency: {})", CURRENCIES.join(", ")),
    };
    let from = chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().format("%Y-%m-%d").to_string();
    let pts: Vec<MetricPoint> = fetch(&key, &from).await?.into_iter().filter_map(|(d, v)| Some(MetricPoint { timestamp: day_ms(chrono::NaiveDate::parse_from_str(&d, "%Y-%m-%d").ok()?), value: v })).collect();
    if pts.is_empty() {
        bail!("ecbfx: no {s} rates since {from}");
    }
    Ok(pts)
}

/// Survey dates: the first day of the survey quarter. Rolling-horizon forecasts are keyed by
/// their target month, `months` after the survey quarter starts; longer-term ones by quarter.
fn survey_date(period: &str, months: u32) -> Option<chrono::NaiveDate> {
    if let Some((y, q)) = period.split_once("-Q") {
        return chrono::NaiveDate::from_ymd_opt(y.parse().ok()?, q.parse::<u32>().ok()? * 3 - 2, 1);
    }
    chrono::NaiveDate::parse_from_str(&format!("{period}-01"), "%Y-%m-%d").ok()?.checked_sub_months(chrono::Months::new(months))
}

async fn spf(symbol: &str) -> Result<Vec<MetricPoint>> {
    let (key, months) = match symbol.to_uppercase().as_str() {
        "HICP_1Y" => ("SPF/M.U2.HICP.POINT.P12M.Q.AVG", 11),
        "HICP_2Y" => ("SPF/M.U2.HICP.POINT.P24M.Q.AVG", 23),
        "HICP_LT" => ("SPF/Q.U2.HICP.POINT.LT.Q.AVG", 0),
        _ => bail!("ecbspf: unknown series '{symbol}' (HICP_1Y, HICP_2Y, HICP_LT)"),
    };
    let pts: Vec<MetricPoint> = fetch(key, "2000").await?.into_iter().filter_map(|(p, v)| Some(MetricPoint { timestamp: day_ms(survey_date(&p, months)?), value: v })).collect();
    if pts.is_empty() {
        bail!("ecbspf: no {symbol} forecasts");
    }
    Ok(pts)
}

#[async_trait]
impl Provider for EcbFx {
    fn id(&self) -> &'static str {
        "ecbfx"
    }
    fn describe(&self) -> &'static str {
        "ECB euro reference exchange rates and the euro effective exchange rate, daily"
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![if s.eq_ignore_ascii_case("EER") { "index, daily, ECB business days".into() } else { format!("{} per EUR, daily ECB reference rate", s.to_uppercase()) }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(fx(symbol, lookback(tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, fx(symbol, now_ms() - 10 * DAY_MS).await?, "")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let mut items: Vec<(String, String)> = vec![("EER".into(), "euro nominal effective exchange rate, 40 trading partners, index (ECB)".into())];
        items.extend(CURRENCIES.iter().map(|c| (c.to_string(), format!("ECB euro reference rate, {c} per EUR, daily"))));
        let refs: Vec<(&str, &str)> = items.iter().map(|(a, b)| (a.as_str(), b.as_str())).collect();
        Ok(list_static("ecbfx", &refs, filter))
    }
}

#[async_trait]
impl Provider for EcbSpf {
    fn id(&self) -> &'static str {
        "ecbspf"
    }
    fn describe(&self) -> &'static str {
        "ECB Survey of Professional Forecasters: euro-area inflation expectations, quarterly"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["HICP inflation, average forecast, quarterly survey".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(spf(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, spf(symbol).await?, "%")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("HICP_1Y", "euro area inflation expectations one year ahead, ECB Survey of Professional Forecasters (SPF), %"),
            ("HICP_2Y", "euro area inflation expectations two years ahead, ECB SPF, %"),
            ("HICP_LT", "euro area longer-term (five years ahead) inflation expectations, ECB SPF, %"),
        ];
        Ok(list_static("ecbspf", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_csv_and_survey_dates() {
        let t = "KEY,FREQ,TIME_PERIOD,OBS_VALUE\nEXR.D.USD.EUR.SP00.A,D,2026-12-03,1.0827\nEXR.D.USD.EUR.SP00.A,D,2026-12-04,\n";
        assert_eq!(rows(t).unwrap(), vec![("2026-12-03".to_string(), 1.0827)]);
        let d = |y, m| chrono::NaiveDate::from_ymd_opt(y, m, 1);
        // The 2026 Q4 survey targets September 2027 one year ahead and September 2028 two years ahead.
        assert_eq!(survey_date("2027-09", 11), d(2026, 10));
        assert_eq!(survey_date("2028-09", 23), d(2026, 10));
        assert_eq!(survey_date("2026-Q4", 0), d(2026, 10));
    }
}
