//! New York Fed Markets API (official, same day). Reference rates in percent: `nyfed:SOFR`,
//! `nyfed:EFFR`, `nyfed:OBFR`, `nyfed:TGCR`, `nyfed:BGCR`, with the day's distribution as metrics
//! `#p1`, `#p25`, `#p75`, `#p99` and `#volume` ($bn). Facility use per day in $bn: `nyfed:SRF`
//! (standing repo facility) and `nyfed:RRP` (overnight reverse repo). Primary dealer positions
//! by series key, weekly, $mn: `nyfed:PDPOSGST-TOT` (Treasuries excluding TIPS, net), with
//! short names `nyfed:PD_UST_POS`, `PD_UST_REPO`, `PD_UST_REVREPO`, `PD_UST_FTD`.
//! Central-bank dollar swap lines, $bn, every weekday: `nyfed:FXSWAP` is the amount outstanding
//! (0 when no foreign central bank is borrowing dollars), `#accepted` the amount traded that day,
//! `#ecb` `#boj` `#boe` `#snb` `#boc` ... the amount outstanding per central bank and `#rate`
//! the amount-weighted rate of what is outstanding. `nyfed:SOMA` is the Fed's portfolio, weekly,
//! $bn (`#bills` `#notesbonds` `#tips` `#mbs`). `nyfed:RESERVE_MGMT` is the Fed's outright bill
//! purchases accepted per operation, $bn (`#submitted`; `#coupons` for coupon, TIPS and FRN
//! purchases).

use super::*;
use crate::http::{get_json, num};
use chrono::{Datelike, NaiveDate};
use serde_json::Value;

pub struct Nyfed;

const BASE: &str = "https://markets.newyorkfed.org/api";

const LIST: &[(&str, &str)] = &[
    ("SOFR", "secured overnight financing rate, %, metrics #p1 #p25 #p75 #p99 #volume"),
    ("TGCR", "tri-party general collateral rate, %"),
    ("BGCR", "broad general collateral rate, %"),
    ("EFFR", "effective federal funds rate, %"),
    ("OBFR", "overnight bank funding rate, %"),
    ("SRF", "standing repo facility, accepted per day, $bn"),
    ("RRP", "overnight reverse repo facility, accepted per day, $bn"),
    ("FXSWAP", "central bank liquidity swap lines (Fed dollar swap line) outstanding, $bn, 0 = no foreign central bank borrowing dollars; #accepted #rate #ecb #boj #boe #snb #boc"),
    ("SOMA", "Fed System Open Market Account holdings (balance sheet, QT), weekly, $bn; #bills #notesbonds #tips #mbs"),
    ("RESERVE_MGMT", "Fed reserve management purchases: outright Treasury bill purchases accepted, $bn; #submitted #coupons"),
    ("PD_UST_POS", "primary dealer net positions in Treasuries excluding TIPS (bond inventory), weekly, $mn"),
    ("PD_UST_REPO", "primary dealer repo financing of Treasuries (cash borrowed, securities out), weekly, $mn"),
    ("PD_UST_REVREPO", "primary dealer reverse repo in Treasuries (cash lent, securities in), weekly, $mn"),
    ("PD_UST_FTD", "primary dealer fails to deliver in Treasuries (settlement fails), weekly, $mn"),
    ("PDPOSGST-TOT", "primary dealer net positions in Treasuries excluding TIPS, weekly, $mn"),
    ("PDPOSCS-TOT", "primary dealer net positions in corporate securities, weekly, $mn"),
    ("PDPOSMBS-TOT", "primary dealer net positions in agency MBS, weekly, $mn"),
];

fn date(ms: i64) -> String {
    chrono::DateTime::from_timestamp_millis(ms).unwrap_or_default().format("%Y-%m-%d").to_string()
}

fn ts(d: &Value) -> Option<i64> {
    Some(day_ms(chrono::NaiveDate::parse_from_str(d.as_str()?, "%Y-%m-%d").ok()?))
}

async fn rates(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let kind = match symbol {
        "SOFR" | "TGCR" | "BGCR" => "secured",
        "EFFR" | "OBFR" => "unsecured",
        _ => unreachable!(),
    };
    let field = match metric {
        None => "percentRate",
        Some("p1") => "percentPercentile1",
        Some("p25") => "percentPercentile25",
        Some("p75") => "percentPercentile75",
        Some("p99") => "percentPercentile99",
        Some("volume") => "volumeInBillions",
        Some(m) => bail!("nyfed: unknown metric '{m}' for {symbol} (supported: p1, p25, p75, p99, volume)"),
    };
    let url = format!("{BASE}/rates/{kind}/{}/search.json?startDate={}&endDate={}", symbol.to_lowercase(), date(start), date(now_ms()));
    let v: Value = get_json(&url).await?;
    Ok(v["refRates"].as_array().into_iter().flatten().filter_map(|r| Some(MetricPoint { timestamp: ts(&r["effectiveDate"])?, value: num(&r[field])? })).collect())
}

/// Accepted amounts summed per operation date, in $bn. Up to three operations a day.
async fn operations(kind: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let n = ((now_ms() - start) / DAY_MS * 3).clamp(10, 3000);
    let url = format!("{BASE}/rp/{kind}/all/results/last/{n}.json");
    let v: Value = get_json(&url).await?;
    let mut by_day: std::collections::BTreeMap<i64, f64> = Default::default();
    for o in v["repo"]["operations"].as_array().into_iter().flatten() {
        if let (Some(t), Some(a)) = (ts(&o["operationDate"]), num(&o["totalAmtAccepted"])) {
            if t >= start {
                *by_day.entry(t).or_default() += a / 1e9;
            }
        }
    }
    Ok(by_day.into_iter().map(|(timestamp, value)| MetricPoint { timestamp, value }).collect())
}

/// Weekly, published about ten days after the as-of date: reach back further than `start`.
async fn dealer(key: &str, start: i64) -> Result<Vec<MetricPoint>> {
    let start = start - 21 * DAY_MS;
    let v: Value = get_json(&format!("{BASE}/pd/get/{key}.json")).await?;
    let pts: Vec<MetricPoint> = v["pd"]["timeseries"].as_array().into_iter().flatten().filter_map(|r| Some(MetricPoint { timestamp: ts(&r["asofdate"])?, value: num(&r["value"])? })).filter(|p| p.timestamp >= start).collect();
    if pts.is_empty() {
        bail!("nyfed: no primary dealer series '{key}' (list keys with `autorekt search dealer --kind instruments`)");
    }
    Ok(pts)
}

/// Short names for primary dealer series keys.
const DEALER: &[(&str, &str)] = &[("PD_UST_POS", "PDPOSGST-TOT"), ("PD_UST_REPO", "PDSORA-UTSETTOT"), ("PD_UST_REVREPO", "PDSIRRA-UTSETTOT"), ("PD_UST_FTD", "PDFTD-USTET")];

/// Central banks with a dollar swap line, and the metric naming each.
const SWAP_BANKS: &[(&str, &str)] = &[
    ("European Central Bank", "ecb"), ("Bank of Japan", "boj"), ("Bank of England", "boe"), ("Swiss National Bank", "snb"), ("Bank of Canada", "boc"),
    ("Monetary Authority of Singapore", "mas"), ("Banco de Mexico", "banxico"), ("Danmarks Nationalbank", "danmarks"), ("Bank of Korea", "bok"),
    ("Reserve Bank of Australia", "rba"), ("Norges Bank", "norges"), ("Reserve Bank of New Zealand", "rbnz"), ("Banco Central do Brasil", "bcb"), ("Sveriges Riksbank", "riksbank"),
];

/// One dollar swap: the dollars a central bank borrows from settlement until maturity.
#[derive(Debug, PartialEq)]
struct Swap {
    bank: &'static str,
    trade: NaiveDate,
    settle: NaiveDate,
    maturity: NaiveDate,
    bn: f64,
    rate: f64,
}

/// Dollar swaps from the FX swap operations file (the Fed's own foreign-currency swaps left out).
fn parse_swaps(text: &str) -> Result<Vec<Swap>> {
    let mut rd = csv::Reader::from_reader(text.as_bytes());
    let h = rd.headers()?.clone();
    let col = |n: &str| h.iter().position(|c| c == n).ok_or_else(|| anyhow::anyhow!("nyfed: column '{n}' missing from the FX swap file"));
    let (cp, ccy, td, sd, md, amt, rate) = (col("Counterparty")?, col("Currency")?, col("Trade Date")?, col("Settlement Date")?, col("Maturity Date")?, col("Amount")?, col("Interest Rate")?);
    let mut out = Vec::new();
    for r in rd.records() {
        let r = r?;
        if &r[ccy] != "USD" {
            continue;
        }
        let bank = SWAP_BANKS.iter().find(|(n, _)| *n == &r[cp]).map(|(_, c)| *c).ok_or_else(|| anyhow::anyhow!("nyfed: unknown swap line counterparty '{}'", &r[cp]))?;
        let d = |i: usize| NaiveDate::parse_from_str(&r[i], "%Y-%m-%d").map_err(|e| anyhow::anyhow!("nyfed: bad date '{}' in the FX swap file: {e}", &r[i]));
        let n = |i: usize| r[i].parse::<f64>().map_err(|e| anyhow::anyhow!("nyfed: bad number '{}' in the FX swap file: {e}", &r[i]));
        out.push(Swap { bank, trade: d(td)?, settle: d(sd)?, maturity: d(md)?, bn: n(amt)? / 1e9, rate: n(rate)? });
    }
    Ok(out)
}

/// One value per weekday from `start` to `end`.
fn swap_series(swaps: &[Swap], metric: Option<&str>, start: NaiveDate, end: NaiveDate) -> Result<Vec<MetricPoint>> {
    if let Some(m) = metric.filter(|m| !matches!(*m, "accepted" | "rate") && !SWAP_BANKS.iter().any(|(_, c)| c == m)) {
        let banks: Vec<&str> = SWAP_BANKS.iter().map(|(_, c)| *c).collect();
        bail!("nyfed: unknown metric '{m}' for FXSWAP (supported: accepted, rate, {})", banks.join(", "));
    }
    let mut out = Vec::new();
    for d in start.iter_days().take_while(|d| *d <= end).filter(|d| d.weekday().number_from_monday() <= 5) {
        let live = swaps.iter().filter(|s| s.settle <= d && d < s.maturity);
        let value = match metric {
            Some("accepted") => swaps.iter().filter(|s| s.trade == d).fold(0.0, |a, s| a + s.bn),
            Some("rate") => match live.fold((0.0, 0.0), |(a, w), s| (a + s.bn, w + s.bn * s.rate)) {
                (a, _) if a == 0.0 => continue,
                (a, w) => w / a,
            },
            Some(bank) => live.filter(|s| s.bank == bank).fold(0.0, |a, s| a + s.bn),
            None => live.fold(0.0, |a, s| a + s.bn),
        };
        out.push(MetricPoint { timestamp: day_ms(d), value });
    }
    Ok(out)
}

/// The whole operations history is one small file, cached for a few hours.
async fn fxswap(metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let today = chrono::Utc::now().date_naive();
    let url = format!("{BASE}/fxs/all/search.csv?startDate=2007-01-01&endDate={today}");
    let swaps = parse_swaps(&cached_text("nyfed/fxswaps.csv", 6 * 3600, &url).await?)?;
    swap_series(&swaps, metric, chrono::DateTime::from_timestamp_millis(start).unwrap_or_default().date_naive(), today)
}

async fn soma(metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let field = match metric {
        None => "total",
        Some(m @ ("bills" | "notesbonds" | "tips" | "mbs")) => m,
        Some(m) => bail!("nyfed: unknown metric '{m}' for SOMA (supported: bills, notesbonds, tips, mbs)"),
    };
    let v: Value = serde_json::from_str(&cached_text("nyfed/soma.json", 12 * 3600, &format!("{BASE}/soma/summary.json")).await?)?;
    let rows = v["soma"]["summary"].as_array().ok_or_else(|| anyhow::anyhow!("nyfed: unexpected SOMA summary response"))?;
    Ok(rows.iter().filter_map(|r| Some(MetricPoint { timestamp: ts(&r["asOfDate"])?, value: num(&r[field])? / 1e9 })).filter(|p| p.timestamp >= start).collect())
}

/// Outright Treasury operations summed per operation date, $bn.
async fn reserve_mgmt(metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let (bills, field) = match metric {
        None => (true, "totalParAmtAccepted"),
        Some("submitted") => (true, "totalParAmtSubmitted"),
        Some("coupons") => (false, "totalParAmtAccepted"),
        Some(m) => bail!("nyfed: unknown metric '{m}' for RESERVE_MGMT (supported: submitted, coupons)"),
    };
    let url = format!("{BASE}/tsy/all/results/summary/search.json?startDate={}&endDate={}", date(start), date(now_ms()));
    let v: Value = get_json(&url).await?;
    let mut by_day: std::collections::BTreeMap<i64, f64> = Default::default();
    for o in v["treasury"]["auctions"].as_array().into_iter().flatten() {
        let is_bills = o["operationType"] == "Outright Bill Purchase";
        if o["operationDirection"] == "P" && is_bills == bills {
            if let (Some(t), Some(a)) = (ts(&o["operationDate"]), num(&o[field])) {
                *by_day.entry(t).or_default() += a / 1e9;
            }
        }
    }
    Ok(by_day.into_iter().map(|(timestamp, value)| MetricPoint { timestamp, value }).collect())
}

async fn series(symbol: &str, metric: Option<&str>, start: i64) -> Result<Vec<MetricPoint>> {
    let s = symbol.to_uppercase();
    match s.as_str() {
        "SOFR" | "TGCR" | "BGCR" | "EFFR" | "OBFR" => rates(&s, metric, start).await,
        "FXSWAP" => fxswap(metric, start).await,
        "SOMA" => soma(metric, start).await,
        "RESERVE_MGMT" => reserve_mgmt(metric, start).await,
        _ if metric.is_some() => bail!("nyfed: {s} has no metrics"),
        k if DEALER.iter().any(|(n, _)| *n == k) => dealer(DEALER.iter().find(|(n, _)| *n == k).unwrap().1, start).await,
        "SRF" => operations("repo", start).await,
        "RRP" => operations("reverserepo", start).await,
        k if k.starts_with("PD") => dealer(k, start).await,
        _ => bail!("nyfed: unknown series '{symbol}' (SOFR, TGCR, BGCR, EFFR, OBFR, SRF, RRP, FXSWAP, SOMA, RESERVE_MGMT, PD_UST_POS, or a primary dealer key like PDPOSGST-TOT)"),
    }
}

fn is_rate(symbol: &str) -> bool {
    matches!(symbol.to_uppercase().as_str(), "SOFR" | "TGCR" | "BGCR" | "EFFR" | "OBFR")
}

#[async_trait]
impl Provider for Nyfed {
    fn id(&self) -> &'static str {
        "nyfed"
    }
    fn describe(&self) -> &'static str {
        "New York Fed: SOFR/EFFR with their distribution, standing repo and reverse repo use, central bank swap lines, SOMA, reserve management purchases, primary dealer positions and financing"
    }
    fn metrics(&self) -> &'static [&'static str] {
        &["p1", "p25", "p75", "p99", "volume", "accepted", "rate", "ecb", "boj", "boe", "snb", "boc", "bills", "notesbonds", "tips", "mbs", "submitted", "coupons"]
    }
    fn notes(&self, s: &str) -> Vec<String> {
        let s = s.split('#').next().unwrap_or(s);
        vec![match s.to_uppercase().as_str() {
            "FXSWAP" => "outstanding each weekday, posted on settlement day; non-zero = a central bank is borrowing dollars".into(),
            "SOMA" => "weekly (Wednesday), same week".into(),
            "RESERVE_MGMT" => "one point per operation, same day".into(),
            u if u.starts_with("PD") => "weekly, about ten days behind".into(),
            _ => "daily, same day".into(),
        }]
    }
    async fn fetch_ohlcv(&self, symbol: &str, tf: Timeframe, range: Range) -> Result<Vec<Bar>> {
        Ok(point_bars(series(symbol, None, lookback(tf, range)).await?, tf, range))
    }
    async fn fetch_ticker(&self, symbol: &str) -> Result<Ticker> {
        point_ticker(symbol, series(symbol, None, now_ms() - 45 * DAY_MS).await?, if is_rate(symbol) { "%" } else { "" })
    }
    async fn fetch_metric(&self, symbol: &str, metric: &str, tf: Timeframe, range: Range) -> Result<Vec<MetricPoint>> {
        Ok(finish_metric(series(symbol, Some(metric), lookback(tf, range)).await?, range))
    }
    async fn list_markets(&self, filter: Option<&str>) -> Result<Vec<MarketInfo>> {
        Ok(list_static("nyfed", LIST, filter))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CSV: &str = "Operation Type,Counterparty,Currency,Trade Date,Settlement Date,Maturity Date,Term (days),Amount,Interest Rate,isSmallValue,Last Updated
U.S. Dollar Liquidity Swap,European Central Bank,USD,2026-11-18,2026-11-19,2026-11-27,8,139000000,4.13,,11/19/2026 16:00:00
U.S. Dollar Liquidity Swap,Bank of England,USD,2026-11-18,2026-11-19,2026-11-27,8,5000000.0,4.13,,11/19/2026 16:00:00
Non-U.S. Dollar Liquidity Swap,European Central Bank,EUR,2026-11-18,2026-11-19,2026-11-27,8,9000000,0.5,Y,11/19/2026 16:00:00
";

    fn d(s: &str) -> NaiveDate {
        NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap()
    }

    #[test]
    fn swap_lines_outstanding_between_settlement_and_maturity() {
        let s = parse_swaps(CSV).unwrap();
        assert_eq!(s.len(), 2, "the Fed's own foreign-currency swap is left out");
        let out = swap_series(&s, None, d("2026-11-18"), d("2026-11-27")).unwrap();
        let v: Vec<f64> = out.iter().map(|p| (p.value * 1000.0).round()).collect();
        // Wed 18 (traded, not settled), Thu 19 .. Thu 26 outstanding, Fri 27 matured.
        assert_eq!(v, vec![0.0, 144.0, 144.0, 144.0, 144.0, 144.0, 144.0, 0.0]);
        let ecb = swap_series(&s, Some("ecb"), d("2026-11-19"), d("2026-11-19")).unwrap();
        assert!((ecb[0].value - 0.139).abs() < 1e-12);
        let acc = swap_series(&s, Some("accepted"), d("2026-11-18"), d("2026-11-19")).unwrap();
        assert!((acc[0].value - 0.144).abs() < 1e-12 && acc[1].value == 0.0);
        assert_eq!(swap_series(&s, Some("rate"), d("2026-11-18"), d("2026-11-20")).unwrap().len(), 2, "no rate without swaps outstanding");
        assert!(swap_series(&s, Some("xyz"), d("2026-11-18"), d("2026-11-20")).is_err());
        assert!(parse_swaps(&CSV.replace("Bank of England", "Bank of Atlantis")).is_err());
    }
}
