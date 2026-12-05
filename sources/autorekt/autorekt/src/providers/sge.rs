//! Shanghai Gold Exchange benchmark price (Shanghai Gold, the yuan gold fix), in CNY per gram:
//! `sge:GOLD_FIX_AM` (morning auction) and `sge:GOLD_FIX_PM` (afternoon auction), daily since
//! 2016. In USD per troy ounce: `sge:GOLD_FIX_PM * 31.1035 / cfets:USDCNY`; the gap to
//! New York gold is the Shanghai premium (positive = Chinese demand pays up).

use super::*;

pub struct Sge;

/// Points of one fix: `[[ms at Beijing midnight, price], ...]` keyed "zp" (AM) or "wp" (PM).
fn parse(json: &[u8], key: &str) -> Result<Vec<MetricPoint>> {
    let v: serde_json::Value = serde_json::from_slice(json)?;
    let pts: Vec<MetricPoint> = v[key]
        .as_array()
        .ok_or_else(|| anyhow::anyhow!("sge: no '{key}' prices in the response"))?
        .iter()
        .filter_map(|p| {
            let date = chrono::DateTime::from_timestamp_millis(p[0].as_i64()? + 8 * 3_600_000)?.date_naive();
            Some(MetricPoint { timestamp: day_ms(date), value: p[1].as_f64()? })
        })
        .collect();
    if pts.is_empty() {
        bail!("sge: no '{key}' prices in the response");
    }
    Ok(pts)
}

async fn series(symbol: &str) -> Result<Vec<MetricPoint>> {
    let key = match symbol.to_uppercase().as_str() {
        "GOLD_FIX_AM" => "zp",
        "GOLD_FIX_PM" => "wp",
        _ => bail!("sge: unknown series '{symbol}' (GOLD_FIX_AM, GOLD_FIX_PM)"),
    };
    parse(&cached_get("sge/benchmark.json", 6 * 3600, "https://en.sge.com.cn/graph/DayilyJzj").await?, key)
}

#[async_trait]
impl Provider for Sge {
    fn id(&self) -> &'static str {
        "sge"
    }
    fn describe(&self) -> &'static str {
        "Shanghai Gold Exchange benchmark gold price (AM and PM fix), CNY per gram, daily"
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["CNY per gram, daily, Beijing business days".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol).await?, "")
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("GOLD_FIX_AM", "Shanghai gold benchmark, morning fix, CNY/g; with USDCNY gives the Shanghai gold premium"),
            ("GOLD_FIX_PM", "Shanghai gold benchmark, afternoon fix, CNY/g; with USDCNY gives the Shanghai gold premium"),
        ];
        Ok(list_static("sge", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn beijing_dates() {
        let j = br#"{"zp":[[1796054400000,770.32],[1796140800000,767.62]],"wp":[[1796140800000,772.98]]}"#;
        let am = parse(j, "zp").unwrap();
        assert_eq!(am[1].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()));
        assert_eq!(parse(j, "wp").unwrap()[0].value, 772.98);
        assert!(parse(j, "xx").is_err());
    }
}
