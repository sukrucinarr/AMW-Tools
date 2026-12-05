//! Daily records of sources that serve a span of days in one request. Each day is kept on disk
//! once fetched, so a span is asked for only when some of its days are not kept yet.

use anyhow::Result;
use chrono::{Datelike, Duration, NaiveDate};
use serde::{de::DeserializeOwned, Serialize};
use std::collections::BTreeMap;
use std::future::Future;

/// Monday-to-Friday dates from `first` to `last`.
pub fn weekdays(first: NaiveDate, last: NaiveDate) -> Vec<NaiveDate> {
    first.iter_days().take_while(|d| *d <= last).filter(|d| d.weekday().number_from_monday() <= 5).collect()
}

/// Records of the weekdays from `first` to `last`, from `cache/<dir>` where kept and otherwise
/// from `fetch(a, b)`, asked for spans of at most `span` calendar days. A day the source has
/// no record for is kept as empty once it is three days old (a holiday); younger ones are asked
/// for again, since they may not be published yet.
pub async fn cached<T, F, Fut>(dir: &str, first: NaiveDate, last: NaiveDate, span: i64, fetch: F) -> Result<BTreeMap<NaiveDate, T>>
where
    T: Serialize + DeserializeOwned,
    F: Fn(NaiveDate, NaiveDate) -> Fut,
    Fut: Future<Output = Result<BTreeMap<NaiveDate, T>>>,
{
    // Rows of one board read the same days at once: one of them fetches, the others read the cache.
    static LOCK: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());
    let _guard = LOCK.lock().await;
    let dir = crate::config::home().join("cache").join(dir);
    let path = |d: NaiveDate| dir.join(format!("{}.json", d.format("%Y%m%d")));
    let mut out = BTreeMap::new();
    let mut missing = Vec::new();
    for d in weekdays(first, last) {
        match std::fs::read_to_string(path(d)) {
            Ok(t) => {
                if let Some(v) = serde_json::from_str::<Option<T>>(&t)? {
                    out.insert(d, v);
                }
            }
            Err(_) => missing.push(d),
        }
    }
    let settled = chrono::Utc::now().date_naive() - Duration::days(3);
    std::fs::create_dir_all(&dir)?;
    let mut i = 0;
    while i < missing.len() {
        let (a, b) = (missing[i], (missing[i] + Duration::days(span - 1)).min(last));
        let mut got = fetch(a, b).await?;
        while i < missing.len() && missing[i] <= b {
            let d = missing[i];
            let v = got.remove(&d);
            if v.is_some() || d <= settled {
                std::fs::write(path(d), serde_json::to_string(&v)?)?;
            }
            if let Some(v) = v {
                out.insert(d, v);
            }
            i += 1;
        }
    }
    Ok(out)
}

/// The dates from `start` to `end` (ms), ending no later than today.
pub fn span(start: i64, end: i64) -> (NaiveDate, NaiveDate) {
    let today = chrono::Utc::now().date_naive();
    let date = |ms: i64| chrono::DateTime::from_timestamp_millis(ms).unwrap_or_default().date_naive();
    (date(start), date(end).min(today))
}
