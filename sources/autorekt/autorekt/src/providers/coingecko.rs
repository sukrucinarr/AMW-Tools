//! CoinGecko public company treasuries (no key): `coingecko:BTC_TREASURY_TOTAL` is the bitcoin
//! held by public companies (Strategy, Metaplanet, miners...), in BTC, and `#companies` how many
//! such companies CoinGecko lists; `coingecko:ETH_TREASURY_TOTAL` the same for ether. Current
//! values only; one response is kept on disk for ten minutes.

use super::*;
use crate::http::num;
use serde_json::Value;

pub struct Coingecko;

async fn holdings(symbol: &str, metric: Option<&str>) -> Result<f64> {
    let coin = match symbol.to_uppercase().as_str() {
        "BTC_TREASURY_TOTAL" => "bitcoin",
        "ETH_TREASURY_TOTAL" => "ethereum",
        _ => bail!("coingecko: unknown series '{symbol}' (BTC_TREASURY_TOTAL, ETH_TREASURY_TOTAL)"),
    };
    let url = format!("https://api.coingecko.com/api/v3/companies/public_treasury/{coin}");
    let v: Value = serde_json::from_str(&cached_text(&format!("coingecko/{coin}.json"), 600, &url).await?)?;
    let value = match metric {
        None => num(&v["total_holdings"]),
        Some("companies") => v["companies"].as_array().map(|c| c.len() as f64),
        Some(m) => bail!("coingecko: unknown metric '{m}' (supported: companies)"),
    };
    value.ok_or_else(|| anyhow::anyhow!("coingecko: unexpected public_treasury response for {coin}"))
}

#[async_trait]
impl Provider for Coingecko {
    fn id(&self) -> &'static str {
        "coingecko"
    }
    fn describe(&self) -> &'static str {
        "CoinGecko: bitcoin and ether held by public companies (corporate treasuries)"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["companies"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        vec![if s.ends_with("#companies") { "companies holding it, current".into() } else { format!("{} held by public companies, current", s.split('_').next().unwrap_or(s).to_uppercase()) }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, _tf: Timeframe, _range: Range) -> Result<Vec<Bar>> {
        Ok(vec![Bar::point(now_ms(), holdings(symbol, None).await?)])
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        Ok(Ticker { symbol: symbol.into(), timestamp: now_ms(), last: holdings(symbol, None).await?, ..Default::default() })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, _tf: Timeframe, _range: Range) -> Result<Vec<MetricPoint>> {
        Ok(vec![MetricPoint { timestamp: now_ms(), value: holdings(symbol, Some(metric)).await? }])
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        const LIST: &[(&str, &str)] = &[
            ("BTC_TREASURY_TOTAL", "bitcoin held by public companies (corporate treasury, Strategy MSTR), BTC; #companies"),
            ("ETH_TREASURY_TOTAL", "ether held by public companies (corporate treasury), ETH; #companies"),
        ];
        Ok(list_static("coingecko", LIST, filter))
    }
}
