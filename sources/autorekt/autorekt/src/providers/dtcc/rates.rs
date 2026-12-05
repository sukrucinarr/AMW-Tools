//! The RATES file: single-currency overnight index swaps (spot and forward-starting) and
//! cross-currency basis swaps.

use super::*;

pub(super) fn parse(zip_bytes: &[u8], d: NaiveDate) -> Result<Day> {
    let mut groups: BTreeMap<String, Vec<(f64, f64)>> = BTreeMap::new();
    each_record(zip_bytes, |c, r| {
        let Some(exec) = c.new_trade(r, d) else { return };
        if let Some((sym, v, n)) = ois(c, r, exec).or_else(|| xccy::basis(c, r, exec)) {
            groups.entry(sym).or_default().push((v, n));
        }
    })?;
    Ok(summarise(groups))
}

/// Series id, fixed rate in percent and notional of an OIS trade, if it is a clean print of a
/// standard spot or forward-starting swap.
fn ois(c: &Cols, r: &StringRecord, exec: NaiveDate) -> Option<(String, f64, f64)> {
    let ccy = r[c.fisn].strip_prefix("NA/Swap OIS ")?;
    let (name, _, _) = INDEXES.iter().find(|(_, x, labels)| *x == ccy && labels.contains(&&r[c.under]))?;
    // Off-platform reports include compressions, backloads and swaption exercises at stale rates.
    let off_platform = matches!(&r[c.platform], "" | "BILT" | "XXXX" | "XOFF");
    if !r[c.upfront].is_empty() || &r[c.package] == "TRUE" || off_platform {
        return None;
    }
    let (e, m) = (date(&r[c.eff])?, date(&r[c.exp])?);
    // Fixed rates are reported as fractions; anything outside -5% to 20% is a misreport.
    let rate = r[c.fx1].parse::<f64>().ok().or_else(|| r[c.fx2].parse().ok()).filter(|x| *x > -0.05 && *x < 0.2)?;
    let notional = c.notional(r, ccy)?;
    let (lead, tenor) = ((e - exec).num_days(), years(e, m));
    let sym = if (0..=5).contains(&lead) {
        let t = TENORS.iter().find(|t| near(tenor, **t, 0.03))?;
        format!("{name}{t}Y")
    } else {
        // Forward starts often fall on the next IMM date: allow about five weeks of offset.
        let (s, t) = FORWARDS.iter().find(|(s, t)| near(years(exec, e), *s, 0.1) && near(tenor, *t, 0.03))?;
        format!("{name}{s}Y{t}Y")
    };
    Some((sym, rate * 100.0, notional))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn swaps_and_basis_from_a_day() {
        let swap = |under: &str, eff: &str, exp: &str, rate: &str, extra: &str| {
            format!("NEWT,TRAD,2026-12-02T15:00:00Z,{eff},{exp},TWSF,FALSE,{extra},NA/Swap OIS USD,{under},\"250,000,000+\",\"250,000,000+\",USD,USD,{rate},,,,,,,")
        };
        let rows = [
            swap("USD-SOFR-OIS Compound", "2026-12-04", "2036-12-04", "0.0468", ""),
            swap("USD-SOFR-COMPOUND", "2026-12-04", "2036-12-04", "0.0470", ""),
            swap("USD-SOFR-COMPOUND", "2026-12-04", "2036-12-04", "0.0490", "UFRO"),
            swap("USD-SOFR-COMPOUND", "2031-12-17", "2036-12-17", "0.0475", ""),
            swap("USD-SOFR CME Term", "2026-12-04", "2036-12-04", "0.0400", ""),
            "NEWT,TRAD,2026-12-02T09:00:00Z,2026-12-04,2031-12-04,BILT,FALSE,PEXH,NA/Swap Flt Flt JPY USD,JPY-TONA-OIS Compound vs USD-SOFR-OIS Compound,\"21,000,000,000\",\"130,000,000\",JPY,USD,,,-0.0026375,0,3,3,,".into(),
            "NEWT,TRAD,2025-02-28T09:00:00Z,2025-03-04,2030-03-04,BGCD,FALSE,,NA/Swap Flt Flt JPY USD,JPY-TONA-OIS Compound vs USD-SOFR-OIS Compound,\"1,000,000,000\",\"7,000,000\",JPY,USD,,,-0.004,0,3,3,,".into(),
        ];
        let day = parse(&tests_archive(&rows), NaiveDate::from_ymd_opt(2026, 12, 2).unwrap()).unwrap();
        let s = day["SOFR10Y"];
        assert_eq!(s.trades, 2);
        assert!((s.value - 4.69).abs() < 1e-9 && (s.notional - 0.5).abs() < 1e-9);
        assert_eq!(day["SOFR5Y5Y"].trades, 1);
        let b = day["XCCY_JPYUSD5Y"];
        assert_eq!(b.trades, 1);
        assert!((b.value + 26.375).abs() < 1e-9 && (b.notional - 21.0).abs() < 1e-9);
        assert_eq!(day.len(), 3);
    }

    fn tests_archive(rows: &[String]) -> Vec<u8> {
        super::super::tests::archive(&rows.iter().map(|s| s.as_str()).collect::<Vec<_>>())
    }
}
