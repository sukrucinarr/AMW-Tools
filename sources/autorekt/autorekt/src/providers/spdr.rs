//! SPDR Gold Shares (GLD) gold holdings, from the fund's daily historical archive (since 2004):
//! `spdr:GLD_TONNES` is the gold in the trust in metric tonnes, `#ounces` in troy ounces. One
//! value per US business day, published the next morning; a falling count means investors
//! redeemed shares (outflows).

use super::*;

pub struct Spdr;

const URL: &str = "https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en";

fn parse(rows: &[Vec<String>], column: &str) -> Result<Vec<MetricPoint>> {
    let head = rows.first().ok_or_else(|| anyhow::anyhow!("spdr: empty archive"))?;
    let col = |name: &str| head.iter().position(|c| c.trim() == name).ok_or_else(|| anyhow::anyhow!("spdr: column '{name}' missing from the archive"));
    let (d, v) = (col("Date")?, col(column)?);
    let pts: Vec<MetricPoint> = rows[1..]
        .iter()
        .filter_map(|r| {
            let date = chrono::NaiveDate::parse_from_str(r.get(d)?.trim(), "%d-%b-%Y").ok()?;
            Some(MetricPoint { timestamp: day_ms(date), value: r.get(v)?.trim().parse().ok()? })
        })
        .collect();
    if pts.is_empty() {
        bail!("spdr: no readable '{column}' rows in the archive");
    }
    Ok(pts)
}

async fn series(symbol: &str, metric: Option<&str>) -> Result<Vec<MetricPoint>> {
    if !symbol.eq_ignore_ascii_case("GLD_TONNES") {
        bail!("spdr: unknown series '{symbol}' (GLD_TONNES)");
    }
    let column = match metric {
        None => "Tonnes of Gold",
        Some("ounces") => "Total Ounces of Gold in the Trust",
        Some(m) => bail!("spdr: unknown metric '{m}' (supported: ounces)"),
    };
    let body = cached_get("spdr/gld.xlsx", 6 * 3600, URL).await?;
    let rows = tokio::task::spawn_blocking(move || crate::xlsx::sheet(&body, Some("US GLD Historical Archive")).map(|s| s.rows)).await??;
    let mut pts = parse(&rows, column)?;
    pts.sort_by_key(|p| p.timestamp);
    Ok(pts)
}

#[async_trait]
impl Provider for Spdr {
    fn id(&self) -> &'static str {
        "spdr"
    }
    fn describe(&self) -> &'static str {
        "SPDR Gold Shares (GLD): gold held by the trust, daily"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["ounces"]
    }
    fn notes(&self, _s: &str) -> Vec<String> {
        vec!["tonnes, daily, published next morning".into()]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None).await?, "")
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("spdr", &[("GLD_TONNES", "gold holdings of the GLD ETF, tonnes (#ounces), daily")], filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_holdings() {
        let r = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let rows = vec![r(&["Date", "Closing Price", "Tonnes of Gold"]), r(&["01-Dec-2026", "330.62", "1031.58"]), r(&["02-Dec-2026", "335.41", "1029.87"])];
        let p = parse(&rows, "Tonnes of Gold").unwrap();
        assert_eq!(p[1].value, 1029.87);
        assert_eq!(p[1].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()));
        assert!(parse(&rows, "Total Ounces of Gold in the Trust").is_err());
    }
}
