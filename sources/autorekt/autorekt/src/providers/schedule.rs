//! Dated events that move dollar liquidity, merged into the macro calendar next to ForexFactory's
//! releases for the same two weeks: Treasury coupon auctions and settlement days (TreasuryDirect),
//! Treasury buybacks (FiscalData), FOMC meeting days and the Fed's H.4.1, H.6, H.8 and Z.1
//! releases (federalreserve.gov), BEA release dates, ECB and RBA policy meeting days, quarterly
//! corporate tax dates and month, quarter and year ends. Each event's source is the currency it
//! concerns; impact follows ForexFactory's 1-3 scale, 3 for days that drain or shift reserves at
//! scale (coupon settlements, tax dates, quarter and year ends). Each source file is cached; a
//! source that fails is reported as a data note and the others still show.

use super::{cached_text, note_issue};
use crate::model::Event;
use anyhow::{bail, Result};
use chrono::{Datelike, NaiveDate, NaiveTime, TimeZone, Weekday};
use chrono_tz::Tz;
use serde_json::Value;
use std::collections::BTreeMap;

const NY: Tz = chrono_tz::America::New_York;

fn event(timestamp: i64, ccy: &str, title: String, body: String, severity: u8) -> Event {
    Event { timestamp, kind: "calendar".into(), source: ccy.into(), title, body, url: None, severity, symbols: vec![] }
}

/// A local date and time in `tz`, in ms; midnight for events that last the whole day.
fn at(tz: Tz, d: NaiveDate, t: Option<NaiveTime>) -> i64 {
    tz.from_local_datetime(&d.and_time(t.unwrap_or(NaiveTime::MIN))).earliest().map_or(0, |x| x.timestamp_millis())
}

/// "01:00 PM", "4:30 p.m." → a time of day.
fn clock(s: &str) -> Option<NaiveTime> {
    NaiveTime::parse_from_str(&s.trim().to_uppercase().replace('.', ""), "%I:%M %p").ok()
}

fn day(s: &str) -> Option<NaiveDate> {
    NaiveDate::parse_from_str(s.get(..10)?, "%Y-%m-%d").ok()
}

fn money(x: f64) -> String {
    format!("${:.0}bn", x / 1e9)
}

/// The only US federal holidays that can fall on a month's last weekday or move a tax date:
/// Memorial Day (last Monday of May) and DC Emancipation Day (April 16, observed on a weekday).
fn holiday(d: NaiveDate) -> bool {
    let memorial = d.month() == 5 && d.weekday() == Weekday::Mon && d.day() > 24;
    let e = NaiveDate::from_ymd_opt(d.year(), 4, 16).unwrap();
    let emancipation = match e.weekday() {
        Weekday::Sat => e.pred_opt().unwrap(),
        Weekday::Sun => e.succ_opt().unwrap(),
        _ => e,
    };
    memorial || d == emancipation
}

fn business(d: NaiveDate) -> bool {
    d.weekday().number_from_monday() <= 5 && !holiday(d)
}

/// Quarterly corporate tax dates (the 15th of April, June, September and December, or the next
/// business day) and the last business day of each month, between `from` and `to`.
fn date_rules(from: NaiveDate, to: NaiveDate) -> Vec<Event> {
    let mut out = Vec::new();
    let mut m = NaiveDate::from_ymd_opt(from.year(), from.month(), 1).unwrap();
    while m <= to {
        let next = m.checked_add_months(chrono::Months::new(1)).unwrap();
        if [4, 6, 9, 12].contains(&m.month()) {
            let mut d = m.with_day(15).unwrap();
            while !business(d) {
                d = d.succ_opt().unwrap();
            }
            out.push((d, "Corporate tax date: quarterly estimated taxes due", "corporate and individual tax payments flow into the TGA and drain bank reserves", 3));
        }
        let mut end = next.pred_opt().unwrap();
        while !business(end) {
            end = end.pred_opt().unwrap();
        }
        let (title, sev) = match m.month() {
            12 => ("Year-end", 3),
            3 | 6 | 9 => ("Quarter-end", 3),
            _ => ("Month-end", 2),
        };
        out.push((end, title, "last business day: bank balance-sheet window dressing, repo and funding pressure", sev));
        m = next;
    }
    out.into_iter().filter(|(d, ..)| *d >= from && *d <= to).map(|(d, t, b, s)| event(at(NY, d, None), "USD", t.into(), format!("all day; {b}"), s)).collect()
}

/// Coupon auctions, and settlement days with everything that settles on them, from
/// TreasuryDirect's announced securities. Settlement days with coupons rank highest.
fn treasury(rows: &[Value], from: NaiveDate, to: NaiveDate) -> Vec<Event> {
    let s = |x: &Value, k: &str| x[k].as_str().unwrap_or("").to_string();
    let mut settle: BTreeMap<NaiveDate, (f64, Vec<String>, f64)> = BTreeMap::new();
    let mut out = Vec::new();
    for x in rows {
        let (Some(amount), Some(issue), Some(auction)) = (crate::http::num(&x["offeringAmount"]), day(&s(x, "issueDate")), day(&s(x, "competitiveAuctionCloseDate"))) else { continue };
        let bill = matches!(s(x, "type").as_str(), "Bill" | "CMB");
        let e = settle.entry(issue).or_default();
        if bill {
            e.2 += amount;
            continue;
        }
        let kind = if s(x, "inflationIndexSecurity") == "Yes" { "TIPS".into() } else if s(x, "floatingRate") == "Yes" { "FRN".into() } else { s(x, "type") };
        let name = format!("{} {kind}", s(x, "originalSecurityTerm"));
        e.0 += amount;
        e.1.push(name.clone());
        if auction >= from && auction <= to {
            let reopen = if s(x, "reopening") == "Yes" { " (reopening)" } else { "" };
            let body = format!("{}, settles {}, CUSIP {}", money(amount), issue.format("%m-%d"), s(x, "cusip"));
            out.push(event(at(NY, auction, clock(&s(x, "competitiveAuctionCloseTime"))), "USD", format!("Treasury {name} auction{reopen}"), body, 2));
        }
    }
    for (d, (coupons, names, bills)) in settle.into_iter().filter(|(d, _)| *d >= from && *d <= to) {
        let mut parts = Vec::new();
        if coupons > 0.0 {
            parts.push(format!("coupons {} ({})", money(coupons), names.join(", ")));
        }
        if bills > 0.0 {
            parts.push(format!("bills {}", money(bills)));
        }
        let title = if coupons > 0.0 { "Treasury coupon settlement" } else { "Treasury bill settlement" };
        out.push(event(at(NY, d, None), "USD", title.into(), format!("all day; {} settle (gross, before maturing debt)", parts.join(" + ")), if coupons > 0.0 { 3 } else { 1 }));
    }
    out
}

fn buybacks(rows: &[Value], from: NaiveDate, to: NaiveDate) -> Vec<Event> {
    let s = |x: &Value, k: &str| x[k].as_str().unwrap_or("").to_string();
    rows.iter()
        .filter_map(|x| {
            let d = day(&s(x, "operation_date")).filter(|d| *d >= from && *d <= to)?;
            let limit = crate::http::num(&x["max_par_amt_redeemed"]).map(|v| format!(", up to {}", money(v))).unwrap_or_default();
            let body = format!("{} {}{limit}, settles {}", s(x, "security_type"), s(x, "maturity_bucket"), s(x, "settlement_date"));
            Some(event(at(NY, d, clock(&s(x, "operation_close_time_est"))), "USD", format!("Treasury buyback ({})", s(x, "operation_type")), body, 2))
        })
        .collect()
}

/// FOMC meeting days and the Fed's balance sheet, money and bank credit releases.
fn fed(v: &Value, from: NaiveDate, to: NaiveDate) -> Result<Vec<Event>> {
    let Some(evs) = v["events"].as_array() else { bail!("unexpected Fed calendar response") };
    let mut out = Vec::new();
    for e in evs {
        let (title, month, days) = (e["title"].as_str().unwrap_or("").trim(), e["month"].as_str().unwrap_or(""), e["days"].as_str().unwrap_or(""));
        let release = ["H.4.1", "H.6 ", "H.8 ", "Z.1 "].iter().any(|r| title.starts_with(r));
        let meeting = title.eq_ignore_ascii_case("FOMC Meeting");
        if !release && !meeting {
            continue;
        }
        for d in days.split(',').filter_map(|x| NaiveDate::parse_from_str(&format!("{month}-{}", x.trim()), "%Y-%m-%d").ok()) {
            if meeting {
                let two_day = e["description"].as_str().unwrap_or("").contains("Two-day");
                if two_day {
                    out.push((d.pred_opt().unwrap(), None, "FOMC meeting, day 1".to_string()));
                }
                out.push((d, None, format!("FOMC meeting{}, statement {}", if two_day { ", day 2" } else { "" }, e["time"].as_str().unwrap_or(""))));
            } else {
                out.push((d, clock(e["time"].as_str().unwrap_or("")), title.to_string()));
            }
        }
    }
    Ok(out.into_iter().filter(|(d, ..)| *d >= from && *d <= to).map(|(d, t, title)| event(at(NY, d, t), "USD", title, if t.is_none() { "all day".into() } else { String::new() }, 2)).collect())
}

fn bea(v: &Value, from: i64, to: i64) -> Result<Vec<Event>> {
    let Some(m) = v.as_object() else { bail!("unexpected BEA release dates response") };
    Ok(m.iter()
        .flat_map(|(name, r)| r["release_dates"].as_array().into_iter().flatten().filter_map(move |d| Some((name, chrono::DateTime::parse_from_rfc3339(d.as_str()?).ok()?.timestamp_millis()))))
        .filter(|(_, t)| *t >= from && *t <= to)
        .map(|(name, t)| event(t, "USD", format!("BEA: {name}"), String::new(), 2))
        .collect())
}

/// Text with tags removed and whitespace collapsed.
fn text(html: &str) -> String {
    let mut out = String::new();
    let mut tag = false;
    for c in html.chars() {
        match c {
            '<' => tag = true,
            '>' => {
                tag = false;
                out.push(' ');
            }
            _ if !tag => out.push(c),
            _ => {}
        }
    }
    out.replace("&ndash;", "-").replace('\u{2013}', "-").replace("&nbsp;", " ").split_whitespace().collect::<Vec<_>>().join(" ")
}

/// ECB Governing Council meetings: a list of `<dt>dd/mm/yyyy</dt><dd>what</dd>`.
fn ecb(html: &str, from: NaiveDate, to: NaiveDate) -> Vec<Event> {
    html.split("<dt>")
        .skip(1)
        .filter_map(|chunk| {
            let (dt, rest) = chunk.split_once("</dt>")?;
            let what = text(rest.split_once("<dd>")?.1.split_once("</dd>")?.0);
            let d = NaiveDate::parse_from_str(text(dt).as_str(), "%d/%m/%Y").ok().filter(|d| *d >= from && *d <= to)?;
            let what = what.strip_prefix("Governing Council of the ECB: ")?;
            what.starts_with("monetary policy meeting").then(|| event(at(chrono_tz::Europe::Berlin, d, None), "EUR", format!("ECB {what}"), "all day".into(), 2))
        })
        .collect()
}

/// RBA Monetary Policy Board meetings: one table per year, the first cell of each month's row
/// holds the meeting days ("8-9 February", "31 March-1 April").
fn rba(html: &str, from: NaiveDate, to: NaiveDate) -> Vec<Event> {
    let mut out = Vec::new();
    for table in html.split("Board meeting schedule ").skip(1) {
        let Some(year) = table.get(..4).and_then(|y| y.parse::<i32>().ok()) else { continue };
        let body = table.split("</table>").next().unwrap_or("");
        for row in body.split("<th scope=\"row\">").skip(1) {
            let Some(cell) = row.split_once("<td>").and_then(|(_, r)| r.split_once("</td>")).map(|(c, _)| text(c)) else { continue };
            let Some((first, last)) = cell.split_once('-') else { continue };
            let date = |s: &str, month: &str| NaiveDate::parse_from_str(&format!("{} {month} {year}", s.trim()), "%d %B %Y").ok();
            let Some(month2) = last.split_whitespace().nth(1) else { continue };
            let first_month = first.split_whitespace().nth(1).unwrap_or(month2);
            let (Some(d1), Some(d2)) = (date(first.split_whitespace().next().unwrap_or(""), first_month), date(last.split_whitespace().next().unwrap_or(""), month2)) else { continue };
            for (d, title) in [(d1, "RBA Monetary Policy Board meeting, day 1"), (d2, "RBA Monetary Policy Board meeting, day 2, decision 14:30 Sydney")] {
                if d >= from && d <= to {
                    out.push(event(at(chrono_tz::Australia::Sydney, d, None), "AUD", title.into(), "all day".into(), 2));
                }
            }
        }
    }
    out
}

async fn json(name: &str, max_age: u64, url: &str) -> Result<Value> {
    let t = cached_text(name, max_age, url).await?;
    Ok(serde_json::from_str(t.trim_start_matches('\u{feff}'))?)
}

/// Events from today through the next two weeks. `ff` is ForexFactory's calendar: BEA releases
/// it already lists (same time, same currency) are left out.
pub async fn events(ff: &[Event]) -> Vec<Event> {
    let now = crate::model::now_ms();
    let today = chrono::Utc::now().with_timezone(&NY).date_naive();
    let to = today + chrono::Duration::days(14);
    let (from_ms, to_ms) = (at(NY, today, None), at(NY, to, None) + 86_400_000);
    let fd = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/buybacks_operations?sort=-operation_date&page%5Bsize%5D=30";
    let (td, bb, fr, be, ec, rb) = tokio::join!(
        json("calendar/treasury-announced.json", 3 * 3600, "https://www.treasurydirect.gov/TA_WS/securities/announced?format=json&days=21"),
        json("calendar/buybacks.json", 12 * 3600, fd),
        json("calendar/fed.json", 86400, "https://www.federalreserve.gov/json/calendar.json"),
        json("calendar/bea.json", 86400, "https://apps.bea.gov/API/signup/release_dates.json"),
        cached_text("calendar/ecb.html", 86400, "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"),
        cached_text("calendar/rba.html", 86400, "https://www.rba.gov.au/schedules-events/board-meeting-schedules.html"),
    );
    let mut out = date_rules(today, to);
    let mut add = |name: &str, r: Result<Vec<Event>>| match r {
        Ok(v) => out.extend(v),
        Err(e) => note_issue(format!("calendar: {name} dates unavailable ({})", e.to_string().lines().next().unwrap_or(""))),
    };
    add("Treasury auction", td.map(|v| treasury(v.as_array().map(|a| a.as_slice()).unwrap_or(&[]), today, to)));
    add("Treasury buyback", bb.map(|v| buybacks(v["data"].as_array().map(|a| a.as_slice()).unwrap_or(&[]), today, to)));
    add("Fed", fr.and_then(|v| fed(&v, today, to)));
    add("BEA", be.and_then(|v| bea(&v, from_ms, to_ms)).map(|v| v.into_iter().filter(|e| !ff.iter().any(|f| f.source == e.source && f.timestamp == e.timestamp)).collect()));
    add("ECB meeting", ec.map(|h| ecb(&h, today, to)));
    add("RBA meeting", rb.map(|h| rba(&h, today, to)));
    out.retain(|e| e.timestamp >= now - 86_400_000);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(s: &str) -> NaiveDate {
        NaiveDate::parse_from_str(s, "%Y-%m-%d").unwrap()
    }

    #[test]
    fn tax_dates_and_month_ends_skip_weekends_and_holidays() {
        let ev = date_rules(d("2027-03-01"), d("2027-06-30"));
        let days: Vec<(String, String)> = ev.iter().map(|e| (chrono::DateTime::from_timestamp_millis(e.timestamp).unwrap().with_timezone(&NY).format("%Y-%m-%d").to_string(), e.title.clone())).collect();
        assert!(days.contains(&("2027-03-31".into(), "Quarter-end".into())));
        // 2027-04-15 is a Thursday; 2027-05-31 is Memorial Day; 2027-06-15 is a Tuesday.
        assert!(days.contains(&("2027-04-15".into(), "Corporate tax date: quarterly estimated taxes due".into())));
        assert!(days.contains(&("2027-05-28".into(), "Month-end".into())));
        assert!(days.contains(&("2027-06-30".into(), "Quarter-end".into())));
        assert_eq!(ev.iter().filter(|e| e.severity == 3).count(), 4);
        // 2028-04-15 is a Saturday and DC Emancipation Day is observed on Monday the 17th.
        let t = date_rules(d("2028-04-01"), d("2028-04-30"));
        assert_eq!(chrono::DateTime::from_timestamp_millis(t[0].timestamp).unwrap().with_timezone(&NY).date_naive(), d("2028-04-18"));
    }

    #[test]
    fn treasury_settlements_add_up_coupons_and_bills() {
        let rows: Vec<Value> = serde_json::from_str(r#"[
            {"type":"Note","originalSecurityTerm":"10-Year","offeringAmount":"39000000000","issueDate":"2026-12-15T00:00:00","competitiveAuctionCloseDate":"2026-12-08T00:00:00","competitiveAuctionCloseTime":"01:00 PM","reopening":"Yes","cusip":"91282CRX1"},
            {"type":"Bond","originalSecurityTerm":"30-Year","offeringAmount":"22000000000","issueDate":"2026-12-15T00:00:00","competitiveAuctionCloseDate":"2026-12-10T00:00:00","competitiveAuctionCloseTime":"01:00 PM","reopening":"Yes","cusip":"912810UY2"},
            {"type":"Bill","originalSecurityTerm":"26-Week","offeringAmount":"82000000000","issueDate":"2026-12-10T00:00:00","competitiveAuctionCloseDate":"2026-12-07T00:00:00","competitiveAuctionCloseTime":"11:30 AM"}
        ]"#).unwrap();
        let ev = treasury(&rows, d("2026-12-03"), d("2026-12-17"));
        let s = ev.iter().find(|e| e.title == "Treasury coupon settlement").unwrap();
        assert_eq!(s.severity, 3);
        assert!(s.body.contains("$61bn (10-Year Note, 30-Year Bond)"), "{}", s.body);
        let a = ev.iter().find(|e| e.title == "Treasury 10-Year Note auction (reopening)").unwrap();
        assert_eq!(a.timestamp, at(NY, d("2026-12-08"), clock("01:00 PM")));
        assert_eq!(ev.iter().find(|e| e.title == "Treasury bill settlement").unwrap().severity, 1);
    }

    #[test]
    fn central_bank_pages() {
        let ecb_html = "<dl><dt> \n16/12/2026\n</dt>\n<dd>\nGoverning Council of the ECB: monetary policy meeting in Frankfurt (Day 1)<br>\n</dd><dt>24/12/2026</dt><dd>Governing Council of the ECB: non-monetary policy meeting</dd></dl>";
        let e = ecb(ecb_html, d("2026-12-01"), d("2026-12-31"));
        assert_eq!(e.len(), 1);
        assert_eq!(e[0].title, "ECB monetary policy meeting in Frankfurt (Day 1)");
        let rba_html = "<caption>Board meeting schedule 2027</caption><tbody><tr><th colspan=\"3\">January</th></tr><tr><th scope=\"row\">February</th><td>8&ndash;9 February</td><td>24 February</td></tr><tr><th scope=\"row\">March</th><td>31 March&ndash;1 April</td><td></td></tr></tbody></table>";
        let r = rba(rba_html, d("2027-01-01"), d("2027-12-31"));
        let days: Vec<NaiveDate> = r.iter().map(|e| chrono::DateTime::from_timestamp_millis(e.timestamp).unwrap().with_timezone(&chrono_tz::Australia::Sydney).date_naive()).collect();
        assert_eq!(days, vec![d("2027-02-08"), d("2027-02-09"), d("2027-03-31"), d("2027-04-01")]);
        assert_eq!(clock("4:30 p.m."), NaiveTime::from_hms_opt(16, 30, 0));
    }
}
