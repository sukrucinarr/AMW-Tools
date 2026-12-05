//! Cross-currency basis swaps: an overnight index in EUR, JPY or GBP against SOFR, with the
//! basis quoted as a spread on the non-USD leg.

use super::*;

/// No basis beyond this has printed since 2008; larger values are unit errors (a basis of -31
/// reported as a decimal reads -310000bp).
const MAX_BP: f64 = 150.0;

/// Series id, basis in bp and non-USD notional of a spot-starting basis swap, if its legs and
/// spread can be read unambiguously.
pub(super) fn basis(c: &Cols, r: &StringRecord, exec: NaiveDate) -> Option<(String, f64, f64)> {
    let ccy = r[c.fisn].strip_prefix("NA/Swap Flt Flt ")?.strip_suffix(" USD").filter(|x| BASIS_CCYS.contains(x))?;
    let labels = |cur: &str| INDEXES.iter().find(|x| x.1 == cur).map_or(&[][..], |x| x.2);
    let (a, b) = r[c.under].split_once(" vs ")?;
    if !(labels(ccy).contains(&a) && labels("USD").contains(&b) || labels(ccy).contains(&b) && labels("USD").contains(&a)) {
        return None;
    }
    // Principal exchanges are normal for these swaps; an upfront fee shifts the quoted spread.
    if r[c.upfront].contains("UFRO") {
        return None;
    }
    let (e, m) = (date(&r[c.eff])?, date(&r[c.exp])?);
    if !(0..=5).contains(&(e - exec).num_days()) {
        return None;
    }
    let t = BASIS_TENORS.iter().find(|t| near(years(e, m), **t, 0.03))?;
    let bp = spread_bp(ccy, [(&r[c.c1], &r[c.s1], &r[c.sn1]), (&r[c.c2], &r[c.s2], &r[c.sn2])])?;
    Some((format!("XCCY_{ccy}USD{t}Y"), bp, c.notional(r, ccy)?))
}

/// The basis in bp on the `ccy` leg from both legs' (currency, spread, notation). One leg must
/// be USD and the other `ccy`, and exactly one must carry a non-zero spread: on the USD leg it
/// counts with the opposite sign. Notation 3 is a decimal fraction and 4 is basis points; any
/// other leaves the unit, and so the value, unknown.
fn spread_bp(ccy: &str, legs: [(&str, &str, &str); 2]) -> Option<f64> {
    if !(legs[0].0 == ccy && legs[1].0 == "USD" || legs[0].0 == "USD" && legs[1].0 == ccy) {
        return None;
    }
    let num = |s: &str| s.replace(',', "").parse::<f64>().ok().filter(|v| *v != 0.0);
    let mut quoted = legs.iter().filter_map(|(cur, s, notation)| num(s).map(|v| (*cur, v, *notation)));
    let (cur, v, notation) = quoted.next()?;
    if quoted.next().is_some() {
        return None;
    }
    let bp = match notation {
        "3" => v * 1e4,
        "4" => v,
        _ => return None,
    };
    let bp = if cur == ccy { bp } else { -bp };
    (bp.abs() <= MAX_BP).then_some(bp)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spreads() {
        let bp = |ccy, legs| spread_bp(ccy, legs).map(|v| (v * 1e6).round() / 1e6);
        assert_eq!(bp("JPY", [("JPY", "-0.0026375", "3"), ("USD", "0", "3")]), Some(-26.375));
        assert_eq!(bp("JPY", [("USD", "0", "3"), ("JPY", "-0.0022", "3")]), Some(-22.0));
        assert_eq!(bp("JPY", [("JPY", "-35", "4"), ("USD", "", "")]), Some(-35.0));
        // On the USD leg the sign flips.
        assert_eq!(bp("EUR", [("USD", "0.0003", "3"), ("EUR", "0", "3")]), Some(-3.0));
        // Unit errors, unknown notation, two spreads, no spread, unclear legs.
        assert_eq!(bp("JPY", [("JPY", "-31", "3"), ("USD", "0", "3")]), None);
        assert_eq!(bp("JPY", [("JPY", "-0.002", ""), ("USD", "0", "3")]), None);
        assert_eq!(bp("EUR", [("EUR", "0.02", "3"), ("USD", "0.018", "3")]), None);
        assert_eq!(bp("GBP", [("GBP", "0", "3"), ("USD", "0", "3")]), None);
        assert_eq!(bp("JPY", [("USD", "-0.002", "3"), ("USD", "0", "3")]), None);
    }
}
