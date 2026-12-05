//! Minimal reader for one worksheet of an .xlsx file: the text of each cell by row and column,
//! and the workbook's date system.

use anyhow::{anyhow, Context, Result};
use chrono::NaiveDate;
use std::io::{Cursor, Read};

pub struct Sheet {
    /// Cell text by row, then zero-based column; missing cells are empty strings.
    pub rows: Vec<Vec<String>>,
    /// Serial dates count days from 1904-01-01 instead of 1899-12-30.
    pub date1904: bool,
}

fn part(z: &mut zip::ZipArchive<Cursor<&[u8]>>, name: &str) -> Result<Option<String>> {
    let mut f = match z.by_name(name) {
        Ok(f) => f,
        Err(zip::result::ZipError::FileNotFound) => return Ok(None),
        Err(e) => return Err(e.into()),
    };
    let mut s = String::new();
    f.read_to_string(&mut s)?;
    Ok(Some(s))
}

/// Zero-based column of a cell reference such as "C12".
fn column(r: &str) -> usize {
    r.chars().take_while(|c| c.is_ascii_alphabetic()).fold(0, |n, c| n * 26 + (c.to_ascii_uppercase() as usize - 'A' as usize + 1)).saturating_sub(1)
}

fn text(n: roxmltree::Node) -> String {
    n.descendants().filter(|t| t.has_tag_name("t")).filter_map(|t| t.text()).collect()
}

/// The sheet named `name`, or the first sheet of the workbook.
pub fn sheet(bytes: &[u8], name: Option<&str>) -> Result<Sheet> {
    const REL: &str = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    let mut z = zip::ZipArchive::new(Cursor::new(bytes)).context("not an xlsx file")?;
    let book = part(&mut z, "xl/workbook.xml")?.context("xlsx: no workbook part")?;
    let book = roxmltree::Document::parse(&book)?;
    let date1904 = book.descendants().find(|n| n.has_tag_name("workbookPr")).and_then(|n| n.attribute("date1904")).is_some_and(|v| v == "1" || v == "true");
    let rid = book
        .descendants()
        .find(|n| n.has_tag_name("sheet") && name.is_none_or(|s| n.attribute("name") == Some(s)))
        .and_then(|n| n.attribute((REL, "id")))
        .ok_or_else(|| anyhow!("xlsx: no sheet '{}'", name.unwrap_or("1")))?;
    let rels = part(&mut z, "xl/_rels/workbook.xml.rels")?.context("xlsx: no workbook relationships")?;
    let rels = roxmltree::Document::parse(&rels)?;
    let target = rels.descendants().find(|n| n.attribute("Id") == Some(rid)).and_then(|n| n.attribute("Target")).context("xlsx: sheet has no file")?;
    let path = target.strip_prefix('/').map_or_else(|| format!("xl/{target}"), str::to_string);
    let strings: Vec<String> = match part(&mut z, "xl/sharedStrings.xml")? {
        Some(x) => roxmltree::Document::parse(&x)?.root_element().children().filter(|n| n.has_tag_name("si")).map(text).collect(),
        None => vec![],
    };
    let xml = part(&mut z, &path)?.with_context(|| format!("xlsx: '{path}' missing"))?;
    let doc = roxmltree::Document::parse(&xml)?;
    let mut rows = vec![];
    for row in doc.descendants().filter(|n| n.has_tag_name("row")) {
        let mut cells: Vec<String> = vec![];
        for c in row.children().filter(|n| n.has_tag_name("c")) {
            let col = c.attribute("r").map(column).unwrap_or(cells.len());
            let v = c.children().find(|n| n.has_tag_name("v")).and_then(|v| v.text()).unwrap_or("");
            let s = match c.attribute("t") {
                Some("s") => v.parse::<usize>().ok().and_then(|i| strings.get(i)).cloned().context("xlsx: bad shared string reference")?,
                Some("inlineStr") => text(c),
                _ => v.to_string(),
            };
            if cells.len() <= col {
                cells.resize(col + 1, String::new());
            }
            cells[col] = s;
        }
        rows.push(cells);
    }
    Ok(Sheet { rows, date1904 })
}

/// Calendar date of a serial day number in the workbook's date system.
pub fn date(serial: f64, date1904: bool) -> Option<NaiveDate> {
    let base = if date1904 { NaiveDate::from_ymd_opt(1904, 1, 1)? } else { NaiveDate::from_ymd_opt(1899, 12, 30)? };
    base.checked_add_signed(chrono::Duration::days(serial.floor() as i64))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn columns_and_dates() {
        assert_eq!(column("A1"), 0);
        assert_eq!(column("D359"), 3);
        assert_eq!(column("AA2"), 26);
        assert_eq!(date(44895.0, true), NaiveDate::from_ymd_opt(2026, 12, 1));
        assert_eq!(date(46357.0, false), NaiveDate::from_ymd_opt(2026, 12, 1));
    }

    #[test]
    fn reads_a_sheet_by_name_or_the_first() {
        let mut buf = Cursor::new(Vec::new());
        let mut w = zip::ZipWriter::new(&mut buf);
        let o = zip::write::SimpleFileOptions::default();
        let files = [
            ("xl/workbook.xml", r#"<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Notes" r:id="rId1"/><sheet name="Data" r:id="rId2"/></sheets></workbook>"#),
            ("xl/_rels/workbook.xml.rels", r#"<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>"#),
            ("xl/sharedStrings.xml", r#"<sst><si><t>Date</t></si><si><r><t>Ton</t></r><r><t>nes</t></r></si><si><t>02-Dec-2026</t></si></sst>"#),
            ("xl/worksheets/sheet1.xml", r#"<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>About</t></is></c></row></sheetData></worksheet>"#),
            ("xl/worksheets/sheet2.xml", r#"<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row><row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>1029.87</v></c></row></sheetData></worksheet>"#),
        ];
        for (name, body) in files {
            w.start_file(name, o).unwrap();
            w.write_all(body.as_bytes()).unwrap();
        }
        w.finish().unwrap();
        let data = sheet(buf.get_ref(), Some("Data")).unwrap();
        assert_eq!(data.rows, vec![vec!["Date", "", "Tonnes"], vec!["02-Dec-2026", "", "1029.87"]]);
        assert!(!data.date1904);
        assert_eq!(sheet(buf.get_ref(), None).unwrap().rows, vec![vec!["About"]]);
        assert!(sheet(buf.get_ref(), Some("Missing")).is_err());
    }
}
