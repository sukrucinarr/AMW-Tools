//! US Treasury data (official). From FiscalData: `treasury:TGA` is the Treasury General Account's
//! closing balance from the Daily Treasury Statement, $bn, one business day behind (FRED's
//! weekly series is a week average); `treasury:CORP_TAX` is corporate income tax deposits per
//! day, $bn (spikes on the quarterly due dates drain reserves into the TGA); `treasury:BUYBACK`
//! is the par amount accepted per Treasury buyback operation, $bn, with `#limit` (the announced
//! maximum) and `#offered`. From TreasuryDirect, auction results by original term, nominal
//! securities only: `treasury:AUCTION_10Y` (also 2Y 3Y 5Y 7Y 20Y 30Y and bills 4W 6W 8W 13W 17W
//! 26W 52W) is the high yield in percent (investment rate for bills), with metrics
//! `#bid_to_cover`, `#indirect_pct` and `#dealer_pct` (competitive awards to indirect bidders and
//! primary dealers as % of the offering amount) and `#accepted` ($bn awarded, incl. the Fed's
//! add-ons beyond the offering).

use super::*;
use crate::http::{get_json, num};
use serde_json::Value;

pub struct Treasury;

const BASE: &str = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting";

const LIST: &[(&str, &str)] = &[
    ("TGA", "Treasury General Account closing balance, daily, $bn"),
    ("CORP_TAX", "corporate income tax deposits to the TGA (tax day drain), daily, $bn"),
    ("BUYBACK", "Treasury buyback operations: par accepted per operation, $bn; #limit #offered"),
    ("AUCTION_2Y", "2-year note auctions: high yield %, #bid_to_cover #indirect_pct #dealer_pct (of offering) #accepted"),
    ("AUCTION_3Y", "3-year note auctions"),
    ("AUCTION_5Y", "5-year note auctions"),
    ("AUCTION_7Y", "7-year note auctions"),
    ("AUCTION_10Y", "10-year note auctions (and reopenings)"),
    ("AUCTION_20Y", "20-year bond auctions"),
    ("AUCTION_30Y", "30-year bond auctions"),
    ("AUCTION_4W", "4-week bill auctions: investment rate %"),
    ("AUCTION_13W", "13-week bill auctions"),
    ("AUCTION_26W", "26-week bill auctions"),
    ("AUCTION_52W", "52-week bill auctions"),
];

fn date(ms: i64) -> String {
    chrono::DateTime::from_timestamp_millis(ms).unwrap_or_default().format("%Y-%m-%d").to_string()
}

fn ts(v: &Value) -> Option<i64> {
    Some(day_ms(chrono::NaiveDate::parse_from_str(v.as_str()?, "%Y-%m-%d").ok()?))
}

async fn rows(path: &str, date_field: &str, filter: &str, fields: &str, start: i64) -> Result<Vec<Value>> {
    let since = format!("{date_field}:gte:{}", date(start));
    let filter = if filter.is_empty() { since } else { format!("{filter},{since}") };
    let url = format!("{BASE}/{path}?filter={filter}&sort={date_field}&page%5Bsize%5D=10000&fields={fields}");
    let v: Value = get_json(&url).await?;
    Ok(v["data"].as_array().cloned().unwrap_or_default())
}

async fn tga(start: i64) -> Result<Vec<MetricPoint>> {
    let filter = "account_type:eq:Treasury%20General%20Account%20(TGA)%20Closing%20Balance";
    let r = rows("dts/operating_cash_balance", "record_date", filter, "record_date,open_today_bal,close_today_bal", start).await?;
    // The closing-balance row carries its value in whichever balance column is filled.
    Ok(r.iter().filter_map(|x| Some(MetricPoint { timestamp: ts(&x["record_date"])?, value: num(&x["close_today_bal"]).or_else(|| num(&x["open_today_bal"]))? / 1000.0 })).collect())
}

/// Values of `field` summed per date and multiplied by `scale` (to $bn).
fn per_day(rows: &[Value], date_field: &str, field: &str, scale: f64) -> Vec<MetricPoint> {
    let mut by_day: std::collections::BTreeMap<i64, f64> = Default::default();
    for x in rows {
        if let (Some(t), Some(v)) = (ts(&x[date_field]), num(&x[field])) {
            *by_day.entry(t).or_default() += v * scale;
        }
    }
    by_day.into_iter().map(|(timestamp, value)| MetricPoint { timestamp, value }).collect()
}

async fn corp_tax(start: i64) -> Result<Vec<MetricPoint>> {
    let filter = "transaction_catg:eq:Taxes%20-%20Corporate%20Income,transaction_type:eq:Deposits";
    let r = rows("dts/deposits_withdrawals_operating_cash", "record_date", filter, "record_date,transaction_today_amt", start).await?;
    Ok(per_day(&r, "record_date", "transaction_today_amt", 1e-3))
}

async fn buyback(metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let field = match metric {
        None => "total_par_amt_accepted",
        Some("limit") => "max_par_amt_redeemed",
        Some("offered") => "total_par_amt_offered",
        Some(m) => bail!("treasury: unknown metric '{m}' for BUYBACK (supported: limit, offered)"),
    };
    let r = rows("od/buybacks_operations", "operation_date", "", &format!("operation_date,{field}"), start).await?;
    Ok(per_day(&r, "operation_date", field, 1e-9))
}

/// Auction term code ("10Y", "13W") → (TreasuryDirect security type, term, days between auctions).
fn term(code: &str) -> Option<(&'static str, String, i64)> {
    let (n, u) = code.split_at(code.len().checked_sub(1)?);
    let n: u32 = n.parse().ok()?;
    Some(match (u, n) {
        ("W", 52) => ("Bill", format!("{n}-Week"), 28),
        ("W", _) => ("Bill", format!("{n}-Week"), 7),
        ("Y", 20 | 30) => ("Bond", format!("{n}-Year"), 31),
        ("Y", _) => ("Note", format!("{n}-Year"), 31),
        _ => return None,
    })
}

/// Results of one auction term. Bills are matched by term; notes and bonds by original term, so
/// reopenings count; cash management bills, TIPS and FRNs are left out.
fn auction_points(rows: &[Value], term: &str, metric: Option<&str>) -> Vec<MetricPoint> {
    let s = |x: &Value, k: &str| x[k].as_str().unwrap_or("").to_string();
    rows.iter()
        .filter(|x| if s(x, "type") == "Bill" { s(x, "securityTerm") == term && s(x, "cashManagementBill") != "Yes" } else { s(x, "originalSecurityTerm") == term })
        .filter(|x| s(x, "floatingRate") != "Yes" && s(x, "inflationIndexSecurity") != "Yes")
        .filter_map(|x| {
            let offering = num(&x["offeringAmount"]).filter(|o| *o > 0.0);
            let value = match metric {
                None => num(&x["highYield"]).or_else(|| num(&x["investmentRate"]))?,
                Some("bid_to_cover") => num(&x["bidToCoverRatio"])?,
                Some("indirect_pct") => num(&x["indirectBiddersCompetitiveParAwarded"])? / offering? * 100.0,
                Some("dealer_pct") => num(&x["primaryDealersCompetitiveParAwarded"])? / offering? * 100.0,
                Some("accepted") => num(&x["grandTotalParAwarded"])? / 1e9,
                Some(_) => return None,
            };
            let day = chrono::NaiveDate::parse_from_str(s(x, "competitiveAuctionCloseDate").get(..10)?, "%Y-%m-%d").ok()?;
            Some(MetricPoint { timestamp: day_ms(day), value })
        })
        .collect()
}

async fn auctions(code: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    if let Some(m) = metric.filter(|m| !["bid_to_cover", "indirect_pct", "dealer_pct", "accepted"].contains(m)) {
        bail!("treasury: unknown metric '{m}' (supported: bid_to_cover, indirect_pct, dealer_pct, accepted)");
    }
    let (kind, t, _) = term(code).ok_or_else(|| anyhow::anyhow!("treasury: unknown auction term '{code}' (e.g. AUCTION_10Y, AUCTION_13W)"))?;
    // One file per security type and span, rounded up to whole years so nearby requests share it.
    let days = ((now_ms() - start) / DAY_MS / 365 + 1) * 365;
    let url = format!("https://www.treasurydirect.gov/TA_WS/securities/auctioned?format=json&type={kind}&days={days}");
    let r: Vec<Value> = serde_json::from_str(&cached_text(&format!("treasury/auctioned-{kind}-{days}.json"), 3600, &url).await?)?;
    Ok(auction_points(&r, &t, metric).into_iter().filter(|p| p.timestamp >= start).collect())
}

async fn series(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    match s.as_str() {
        "TGA" | "CORP_TAX" if metric.is_some() => bail!("treasury: {s} has no metrics"),
        "TGA" => tga(start).await,
        "CORP_TAX" => corp_tax(start).await,
        "BUYBACK" => buyback(metric, start).await,
        _ => match s.strip_prefix("AUCTION_") {
            Some(code) => auctions(code, metric, start).await,
            None => bail!("treasury: unknown series '{symbol}' (TGA, CORP_TAX, BUYBACK, AUCTION_10Y, AUCTION_13W, ...)"),
        },
    }
}

/// Daily series look back by business days; auctions and buybacks by their own spacing.
fn start(symbol: &str, tf: Timeframe, range: Range) -> i64 {
    let s = symbol.to_uppercase();
    let every = match s.strip_prefix("AUCTION_").and_then(term) {
        Some((_, _, days)) => days,
        None if s == "BUYBACK" => 7,
        None => return lookback(tf, range),
    };
    range.start.unwrap_or_else(|| range.end_ms() - (range.limit as i64 + 1) * every * DAY_MS)
}

#[async_trait]
impl Provider for Treasury {
    fn id(&self) -> &'static str {
        "treasury"
    }
    fn describe(&self) -> &'static str {
        "US Treasury: daily TGA balance and corporate tax receipts, buybacks, auction results (yield, bid-to-cover, buyer mix)"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["bid_to_cover", "indirect_pct", "dealer_pct", "accepted", "limit", "offered"]
    }
    fn notes(&self, symbol: &str) -> Vec<String> {
        vec![match symbol.to_uppercase().as_str() {
            "TGA" => "daily, one business day behind".into(),
            "CORP_TAX" => "daily deposits, one business day behind".into(),
            "BUYBACK" => "one point per buyback operation".into(),
            _ => "one point per auction, same day".into(),
        }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, start(symbol, tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        let pct = symbol.to_uppercase().starts_with("AUCTION_");
        point_ticker(symbol, series(symbol, None, now_ms() - 120 * DAY_MS).await?, if pct { "%" } else { "" })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), start(symbol, tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("treasury", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auction_shares_are_of_the_offering() {
        let rows: Vec<Value> = serde_json::from_str(r#"[
            {"type":"Note","securityTerm":"10-Year","originalSecurityTerm":"10-Year","competitiveAuctionCloseDate":"2026-11-10T00:00:00","highYield":"5.020","bidToCoverRatio":"2.46","offeringAmount":"42000000000","primaryDealersCompetitiveParAwarded":"4080513500","indirectBiddersCompetitiveParAwarded":"25566955000","grandTotalParAwarded":"50519618200","floatingRate":"No","inflationIndexSecurity":"No"},
            {"type":"Note","securityTerm":"3-Year","originalSecurityTerm":"3-Year","competitiveAuctionCloseDate":"2026-11-09T00:00:00","highYield":"4.627","offeringAmount":"58000000000"},
            {"type":"Bill","securityTerm":"13-Week","originalSecurityTerm":"26-Week","competitiveAuctionCloseDate":"2026-11-30T00:00:00","highYield":"","investmentRate":"4.170","offeringAmount":"95000000000","cashManagementBill":"No"}
        ]"#).unwrap();
        let y = auction_points(&rows, "10-Year", None);
        assert_eq!(y.len(), 1);
        assert_eq!(y[0].value, 5.02);
        assert_eq!(y[0].timestamp, day_ms(chrono::NaiveDate::from_ymd_opt(2026, 11, 10).unwrap()));
        assert!((auction_points(&rows, "10-Year", Some("dealer_pct"))[0].value - 9.7155).abs() < 1e-3);
        assert!((auction_points(&rows, "10-Year", Some("indirect_pct"))[0].value - 60.874).abs() < 1e-3);
        assert!((auction_points(&rows, "10-Year", Some("accepted"))[0].value - 50.5196182).abs() < 1e-6);
        assert_eq!(auction_points(&rows, "13-Week", None)[0].value, 4.17);
        assert_eq!(term("10Y").unwrap().0, "Note");
        assert_eq!(term("30Y").unwrap().0, "Bond");
        assert_eq!(term("52W").unwrap().2, 28);
    }
}
