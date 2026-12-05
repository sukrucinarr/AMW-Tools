//! IMF Currency Composition of Official Foreign Exchange Reserves (COFER), quarterly:
//! `imf:COFER_USD_SHARE` is the US dollar's share of the world's allocated foreign exchange
//! reserves, in percent (also EUR, JPY, GBP, CNY, CHF, AUD, CAD). Dated at quarter end, published
//! about three months later.

use super::*;

pub struct Imf;

const CURRENCIES: &[&str] = &["USD", "EUR", "JPY", "GBP", "CNY", "CHF", "AUD", "CAD"];

/// `<Obs TIME_PERIOD="2026-Q2" OBS_VALUE="56.70"/>` elements, dated at the end of the quarter.
fn parse(xml: &str) -> Result<Vec<MetricPoint>> {
    let doc = roxmltree::Document::parse(xml)?;
    Ok(doc
        .descendants()
        .filter(|n| n.has_tag_name("Obs"))
        .filter_map(|n| {
            let (y, q) = n.attribute("TIME_PERIOD")?.split_once("-Q")?;
            let (y, q): (i32, u32) = (y.parse().ok()?, q.parse().ok()?);
            let next = if q == 4 { chrono::NaiveDate::from_ymd_opt(y + 1, 1, 1)? } else { chrono::NaiveDate::from_ymd_opt(y, q * 3 + 1, 1)? };
            Some(MetricPoint { timestamp: day_ms(next.pred_opt()?), value: n.attribute("OBS_VALUE")?.parse().ok()? })
        })
        .collect())
}

async fn series(symbol: &str) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    let Some(ccy) = s.strip_prefix("COFER_").and_then(|r| r.strip_suffix("_SHARE")).filter(|c| CURRENCIES.contains(c)) else {
        bail!("imf: unknown series '{symbol}' (COFER_USD_SHARE, COFER_EUR_SHARE, COFER_JPY_SHARE, COFER_GBP_SHARE, COFER_CNY_SHARE, COFER_CHF_SHARE, COFER_AUD_SHARE, COFER_CAD_SHARE)");
    };
    let url = format!("https://api.imf.org/external/sdmx/2.1/data/IMF.STA,COFER/G001.AFXRA.CI_{ccy}.SHRO_PT.Q?startPeriod=1999");
    let body = cached_get(&format!("imf/cofer_{ccy}.xml"), 24 * 3600, &url).await?;
    let mut pts = parse(&String::from_utf8_lossy(&body))?;
    if pts.is_empty() {
        bail!("imf: no COFER {ccy} share in the response");
    }
    pts.sort_by_key(|p| p.timestamp);
    Ok(pts)
}

#[async_trait]
impl Provider for Imf {
    fn id(&self) -> &'static str {
        "imf"
    }
    fn describe(&self) -> &'static str {
        "IMF COFER: currency shares of world foreign exchange reserves, quarterly"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["quarterly, share of allocated reserves, about a quarter behind".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol).await?, "%")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        let items: Vec<(String, String)> = CURRENCIES.iter().map(|c| (format!("COFER_{c}_SHARE"), format!("{c} share of world foreign exchange reserves (central bank reserves, COFER), quarterly, %"))).collect();
        let refs: Vec<(&str, &str)> = items.iter().map(|(a, b)| (a.as_str(), b.as_str())).collect();
        Ok(list_static("imf", &refs, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quarter_end_dates() {
        let x = r#"<m:Data xmlns:m="x"><m:DataSet><Series FXR_CURRENCY="CI_USD"><Obs TIME_PERIOD="2025-Q4" OBS_VALUE="56.52"/><Obs TIME_PERIOD="2026-Q2" OBS_VALUE="56.70"/></Series></m:DataSet></m:Data>"#;
        let p = parse(x).unwrap();
        assert_eq!(p[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2025, 12, 31).unwrap()));
        assert_eq!((p[1].timestamp, p[1].value), (day_ms(chrono::NaiveDate::from_ymd_opt(2026, 6, 30).unwrap()), 56.70));
    }
}
