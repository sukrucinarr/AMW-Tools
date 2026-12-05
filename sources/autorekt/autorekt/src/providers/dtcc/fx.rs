//! The FOREX file: vanilla FX options per currency pair, as the notional of puts over calls.

use super::*;

pub(super) fn parse(zip_bytes: &[u8], d: NaiveDate) -> Result<Day> {
    // pair -> (put notional, call notional, trades), USD
    let mut sums: BTreeMap<String, (f64, f64, usize)> = BTreeMap::new();
    each_record(zip_bytes, |c, r| {
        if c.new_trade(r, d).is_none() {
            return;
        }
        if let Some((sym, put, usd)) = option(c, r) {
            let s = sums.entry(sym).or_default();
            if put { s.0 += usd } else { s.1 += usd }
            s.2 += 1;
        }
    })?;
    Ok(sums
        .into_iter()
        .filter(|(_, (_, call, _))| *call > 0.0)
        .map(|(k, (put, call, n))| (k, Stat { value: put / call, trades: n, notional: (put + call) / 1e9 }))
        .collect())
}

/// Series id, whether it is a put on the pair as quoted, and the USD notional of a vanilla option.
fn option(c: &Cols, r: &StringRecord) -> Option<(String, bool, f64)> {
    let w: Vec<&str> = r[c.fisn].split(' ').collect();
    let ["NA/O", "Van", kind @ ("Put" | "Call"), x, y] = w[..] else { return None };
    let (base, quote) = *FX_PAIRS.iter().find(|(b, q)| (*b, *q) == (x, y) || (*b, *q) == (y, x))?;
    let put = is_put(base, quote, kind == "Put", x, &r[c.put_ccy], &r[c.call_ccy])?;
    if (&r[c.c1] == "USD") == (&r[c.c2] == "USD") {
        return None;
    }
    Some((format!("FXOPT_{base}{quote}"), put, c.notional(r, "USD")?))
}

/// Whether an option named a put (or call) on currency `x` is a put on `base`/`quote`: a EUR put
/// (USD call) is a put on EUR/USD, a JPY put (USD call) a call on USD/JPY. The put and call
/// currency fields must say the same as the name; when they are missing or contradict it, the
/// direction is unknown and the trade is dropped.
fn is_put(base: &str, quote: &str, put_on_x: bool, x: &str, put_ccy: &str, call_ccy: &str) -> Option<bool> {
    let named = put_on_x == (x == base);
    let field_put = put_ccy == base || call_ccy == quote;
    let field_call = put_ccy == quote || call_ccy == base;
    (field_put != field_call && field_put == named).then_some(named)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn directions() {
        assert_eq!(is_put("EUR", "USD", true, "EUR", "EUR", "USD"), Some(true));
        assert_eq!(is_put("EUR", "USD", true, "EUR", "", "USD"), Some(true));
        assert_eq!(is_put("USD", "JPY", true, "JPY", "JPY", "USD"), Some(false));
        assert_eq!(is_put("USD", "JPY", false, "JPY", "", "JPY"), Some(true));
        // Name and fields disagree, or no fields: dropped.
        assert_eq!(is_put("USD", "JPY", false, "JPY", "", "USD"), None);
        assert_eq!(is_put("EUR", "USD", true, "EUR", "", ""), None);
    }

    #[test]
    fn put_call_from_a_day() {
        let opt = |fisn: &str, put: &str, call: &str, eur: &str, usd: &str| {
            format!("NEWT,TRAD,2026-12-02T10:00:00Z,,2027-03-02,XOFF,FALSE,,{fisn},EUR USD,\"{eur}\",\"{usd}\",EUR,USD,,,,,,,{put},{call}")
        };
        let rows = [
            opt("NA/O Van Put EUR USD", "EUR", "USD", "18,000,000", "20,000,000"),
            opt("NA/O Van Put EUR USD", "EUR", "", "9,000,000", "10,000,000"),
            opt("NA/O Van Call EUR USD", "USD", "EUR", "9,000,000", "10,000,000"),
            opt("NA/O Van Call EUR USD", "", "EUR", "9,000,000", "10,000,000"),
            opt("NA/O Van Call EUR USD", "EUR", "", "9,000,000", "10,000,000"),
            opt("NA/O Bar Put EUR USD", "EUR", "USD", "9,000,000", "10,000,000"),
        ];
        let rows: Vec<&str> = rows.iter().map(|s| s.as_str()).collect();
        let day = parse(&super::super::tests::archive(&rows), NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()).unwrap();
        let s = day["FXOPT_EURUSD"];
        assert_eq!(s.trades, 4);
        assert!((s.value - 1.5).abs() < 1e-9 && (s.notional - 0.05).abs() < 1e-9);
    }
}
