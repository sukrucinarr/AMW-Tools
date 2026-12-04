"""Document parsing subsystem for DocPilot.

Provides HTML and PDF extraction preserving financial tables in pipe-delimited format,
sanitizing inline XBRL and hidden elements, detecting 10-K Item headings, skipping
Table of Contents blocks, and handling PyMuPDF document extraction.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import re
from typing import Any

from bs4 import BeautifulSoup, Comment

logger = logging.getLogger(__name__)

# 10-K Item Heading Regex: Matches Item 1, 1A, 1B, 1C, 2, ..., 16 at line start or newline
ITEM_HEADING_REGEX = re.compile(
    r"(?:^|\n)\s*(?:ITEM|Item)\s+([0-9]{1,2}[A-Z]?)\.?\s*([^\n\r<]{0,120})",
    re.IGNORECASE,
)

# Inline reference regex to avoid false positives (e.g., "as discussed in Item 7")
INLINE_ITEM_REF_REGEX = re.compile(
    r"(?:as\s+(?:discussed|described|noted|set\s+forth|disclosed)\s+in\s+Item|"
    r"refer\s+to\s+Item|"
    r"see\s+Item|"
    r"under\s+Item|"
    r"in\s+accordance\s+with\s+Item)",
    re.IGNORECASE,
)

# Canonical 10-K section titles for standard Items
CANONICAL_ITEM_TITLES: dict[str, str] = {
    "1": "Business",
    "1A": "Risk Factors",
    "1B": "Unresolved Staff Comments",
    "1C": "Cybersecurity",
    "2": "Properties",
    "3": "Legal Proceedings",
    "4": "Mine Safety Disclosures",
    "5": "Market for Registrant's Common Equity and Related Stockholder Matters",
    "6": "[Reserved]",
    "7": "Management's Discussion and Analysis of Financial Condition and Results of Operations",
    "7A": "Quantitative and Qualitative Disclosures About Market Risk",
    "8": "Financial Statements and Supplementary Data",
    "9": "Changes in and Disagreements with Accountants on Accounting and Financial Disclosure",
    "9A": "Controls and Procedures",
    "9B": "Other Information",
    "9C": "Disclosure Regarding Foreign Jurisdictions that Prevent Inspections",
    "10": "Directors, Executive Officers and Corporate Governance",
    "11": "Executive Compensation",
    "12": "Security Ownership of Certain Beneficial Owners and Management",
    "13": "Certain Relationships and Related Transactions, and Director Independence",
    "14": "Principal Accountant Fees and Services",
    "15": "Exhibits and Financial Statement Schedules",
    "16": "Form 10-K Summary",
}


@dataclass
class Section:
    """Represents a coherent section of an SEC filing or PDF document.

    Attributes:
        ticker: Uppercase ticker symbol (e.g., 'NVDA', 'AAPL').
        fiscal_year: Four-digit fiscal year (e.g., 2024).
        item: Normalized 10-K item identifier (e.g., '1', '1A', '7', '7A', '8').
        title: Clean descriptive title of the section.
        text: Normalized body text with preserved pipe-delimited tables.
        page: Optional page number where section begins (for PDFs; None for HTML).
    """

    ticker: str
    fiscal_year: int
    item: str
    title: str
    text: str
    page: int | None = None


def clean_html(html_content: str) -> BeautifulSoup:
    """Parses HTML content, stripping non-content tags and hidden elements.

    Preserves inline number wrappers (like <ix:nonFraction>) while stripping
    <script>, <style>, <noscript>, <ix:header>, and display:none elements.
    """
    try:
        soup = BeautifulSoup(html_content, "lxml")
    except Exception:
        soup = BeautifulSoup(html_content, "html.parser")

    # Remove comments
    for comment in soup.find_all(text=lambda text: isinstance(text, Comment)):
        comment.extract()

    # Decompose script, style, noscript
    for tag_name in ["script", "style", "noscript"]:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    # Decompose <ix:header> metadata block (do NOT decompose ix:nonFraction or ix:nonNumeric)
    for tag in soup.find_all(lambda t: t.name and t.name.lower() == "ix:header"):
        tag.decompose()

    # Decompose elements with display:none in style attribute
    for tag in soup.find_all(attrs={"style": True}):
        style_val = str(tag.get("style", "")).lower().replace(" ", "")
        if "display:none" in style_val:
            tag.decompose()

    # Decompose elements with hidden attribute
    for tag in soup.find_all(attrs={"hidden": True}):
        tag.decompose()

    return soup


def table_to_pipe_text(table_elem: Any) -> str:
    """Converts an HTML <table> element into pipe-delimited text rows.

    Each <tr> is converted to one line: 'cell_1 | cell_2 | cell_3'.
    Whitespace within cells is collapsed, and non-breaking spaces are converted.
    """
    rows_text: list[str] = []

    for tr in table_elem.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue

        row_cells: list[str] = []
        for cell in cells:
            raw_text = cell.get_text(separator=" ").replace("\xa0", " ")
            clean_text = " ".join(raw_text.split())
            row_cells.append(clean_text)

        if any(row_cells):
            rows_text.append(" | ".join(row_cells))

    if not rows_text:
        return ""
    return "\n" + "\n".join(rows_text) + "\n"


def replace_tables_with_text(soup: BeautifulSoup) -> None:
    """Replaces all <table> elements in BeautifulSoup tree with pipe-delimited text.

    Processes in reverse DOM order so nested tables are processed before parent tables.
    """
    for table in reversed(soup.find_all("table")):
        pipe_text = table_to_pipe_text(table)
        table.replace_with(soup.new_string(pipe_text))


def normalize_item_title(item: str, extracted_title: str) -> str:
    """Normalizes extracted section title using standard 10-K titles."""
    clean_title = " ".join(extracted_title.strip().split())
    clean_title = clean_title.lstrip(".-—: ").strip()

    # If title is very short or missing, use canonical title
    canonical = CANONICAL_ITEM_TITLES.get(item.upper())
    if canonical:
        if not clean_title or len(clean_title) < 4:
            return canonical
        return clean_title
    return clean_title or f"Item {item}"


# Tags that start a new line in the rendered page. Everything else (span, ix:nonFraction, a, b…)
# is inline and must be joined WITHOUT a separator: EDGAR wraps every number in its own inline tag,
# so a "\n" separator would turn "$9.0 billion" into "$\n9.0\nbillion" and break both the LLM's
# reading of figures and BM25 matching.
BLOCK_TAGS = ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "section")

# Page furniture that EDGAR's HTML repeats on every printed page.
PAGE_NUMBER_LINE = re.compile(r"^\s*(?:page\s+)?-?\s*\d{1,3}\s*-?\s*$", re.IGNORECASE)
TOC_LINE = re.compile(r"^\s*table\s+of\s+contents\s*$", re.IGNORECASE)


def html_to_text(soup: BeautifulSoup) -> str:
    """Renders cleaned HTML to text, with line breaks only at block-level elements."""
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(BLOCK_TAGS):
        tag.insert_after("\n")
    text = soup.get_text(separator="")
    text = text.replace("\xa0", " ")
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def strip_page_furniture(text: str, min_repeats: int = 5) -> str:
    """Removes page numbers, 'Table of Contents' links and running headers/footers.

    A running footer like "Apple Inc. | 2026 Form 10-K | 3" differs only by its page number, so
    lines are compared with digits masked: any short line whose masked form repeats on at least
    `min_repeats` pages is page furniture. Lines with real content almost never repeat verbatim
    that often, and table rows are protected because they contain several " | " cells with numbers
    that differ from row to row before masking only in rare cases (and are long).
    """
    lines = text.split("\n")
    masked = [re.sub(r"\d+", "#", line.strip()) for line in lines]
    counts: dict[str, int] = {}
    for m in masked:
        if m:
            counts[m] = counts.get(m, 0) + 1

    kept: list[str] = []
    for line, m in zip(lines, masked):
        stripped = line.strip()
        if PAGE_NUMBER_LINE.match(stripped) or TOC_LINE.match(stripped):
            continue
        repeats = counts.get(m, 0)
        is_running_line = (
            # "Apple Inc. | 2026 Form 10-K | 3": short, repeated, ends in a page number
            (len(stripped) < 80 and repeats >= min_repeats and m.endswith("#") and m != "#")
            # "PART I" printed at the top of every page (MSFT): very short and very frequent
            or (len(stripped) < 40 and repeats >= 10)
        )
        if is_running_line:
            continue
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept))


def extract_sections_from_html(
    html_content: str,
    ticker: str,
    fiscal_year: int,
) -> list[Section]:
    """Extracts 10-K sections from raw HTML filing content."""
    soup = clean_html(html_content)
    replace_tables_with_text(soup)

    full_text = strip_page_furniture(html_to_text(soup))

    # Find candidate item headings
    candidates: list[dict[str, Any]] = []
    for match in ITEM_HEADING_REGEX.finditer(full_text):
        start_idx = match.start()
        # Check if preceded by inline citation context
        preceding = full_text[max(0, start_idx - 60):start_idx]
        if INLINE_ITEM_REF_REGEX.search(preceding):
            continue

        raw_item = match.group(1).upper()
        raw_title = match.group(2)
        candidates.append({
            "item": raw_item,
            "title": raw_title,
            "start": match.start(),
            "end": match.end(),
        })

    if not candidates:
        return [Section(
            ticker=ticker.upper(),
            fiscal_year=fiscal_year,
            item="FULL",
            title="Complete Document",
            text=full_text.strip(),
        )]

    # Two-Stage TOC Skipping:
    # In TOC blocks, consecutive headings are close together (< 400 chars).
    # The true body start is the first Item 1 (or 1A) followed by substantial text (> 1,200 chars).
    body_start_cutoff = 0
    cutoff_found = False

    for i, cand in enumerate(candidates):
        if cand["item"] in ("1", "1A"):
            next_start = candidates[i + 1]["start"] if i + 1 < len(candidates) else len(full_text)
            span_len = next_start - cand["end"]
            if span_len > 1200:
                body_start_cutoff = cand["start"]
                cutoff_found = True
                break

    # If cutoff wasn't found through the 1200-char rule, check if first candidate has large span
    if not cutoff_found and len(candidates) > 0:
        first_span = (candidates[1]["start"] - candidates[0]["end"]) if len(candidates) > 1 else len(full_text)
        if first_span > 500:
            body_start_cutoff = candidates[0]["start"]

    # Filter candidates to only those appearing at or after body_start_cutoff
    body_candidates = [c for c in candidates if c["start"] >= body_start_cutoff]

    if not body_candidates:
        body_candidates = candidates

    # Build sections
    sections: list[Section] = []
    for i, cand in enumerate(body_candidates):
        start_pos = cand["end"]
        end_pos = body_candidates[i + 1]["start"] if i + 1 < len(body_candidates) else len(full_text)
        section_text = full_text[start_pos:end_pos].strip()

        # Only accept if section contains content
        if section_text:
            norm_title = normalize_item_title(cand["item"], cand["title"])
            sections.append(Section(
                ticker=ticker.upper(),
                fiscal_year=fiscal_year,
                item=cand["item"],
                title=norm_title,
                text=section_text,
            ))

    if not sections:
        sections.append(Section(
            ticker=ticker.upper(),
            fiscal_year=fiscal_year,
            item="FULL",
            title="Complete Document",
            text=full_text.strip(),
        ))

    return sections


def repair_pdf_hyphenation(text: str) -> str:
    """Repairs soft hyphens broken across lines in justified PDF text."""
    return re.sub(r"([a-zA-Z]+)-\n([a-z]+)", r"\1\2", text)


def extract_sections_from_pdf(
    pdf_path: Path | str,
    ticker: str,
    fiscal_year: int,
) -> list[Section]:
    """Extracts 10-K sections from a PDF file using PyMuPDF (fitz)."""
    import pymupdf as fitz

    doc = fitz.open(str(pdf_path))
    num_pages = len(doc)
    page_texts: list[str] = []

    # Step 1: Collect page lines and compute line frequencies across pages
    line_counts: dict[str, int] = {}
    for page_idx in range(num_pages):
        page = doc[page_idx]
        text = page.get_text("text")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        unique_page_lines = set(lines)
        for line in unique_page_lines:
            line_counts[line] = line_counts.get(line, 0) + 1
        page_texts.append(text)

    # Repeating header/footer lines present on >= 50% of pages (for documents with >= 3 pages)
    min_pages_repeat = max(2, int(num_pages * 0.50))
    repeated_lines = {line for line, count in line_counts.items() if count >= min_pages_repeat}

    page_num_regex = re.compile(r"^(?:page\s*)?-?\s*\d+\s*-?$", re.IGNORECASE)
    page_slash_regex = re.compile(r"^\d+\s*/\s*\d+$")

    # Step 2: Clean each page text
    cleaned_pages: list[tuple[int, str]] = []  # (page_number_1based, clean_text)
    for page_idx, raw_page_text in enumerate(page_texts, start=1):
        filtered_lines = []
        for line in raw_page_text.splitlines():
            s_line = line.strip()
            if not s_line:
                continue
            if s_line in repeated_lines:
                continue
            if page_num_regex.match(s_line) or page_slash_regex.match(s_line):
                continue
            filtered_lines.append(line)

        cleaned_text = "\n".join(filtered_lines)
        cleaned_text = repair_pdf_hyphenation(cleaned_text)
        cleaned_pages.append((page_idx, cleaned_text))

    # Step 3: Combine pages while tracking page offsets
    full_text_parts: list[str] = []
    char_page_map: list[tuple[int, int]] = []  # (char_start_offset, page_number)
    current_offset = 0

    for page_num, text in cleaned_pages:
        char_page_map.append((current_offset, page_num))
        full_text_parts.append(text)
        current_offset += len(text) + 2  # accounted for joining separator

    combined_text = "\n\n".join(full_text_parts)

    def offset_to_page(offset: int) -> int:
        best_page = 1
        for start_pos, page_num in char_page_map:
            if offset >= start_pos:
                best_page = page_num
            else:
                break
        return best_page

    # Find item headings
    candidates: list[dict[str, Any]] = []
    for match in ITEM_HEADING_REGEX.finditer(combined_text):
        start_idx = match.start()
        preceding = combined_text[max(0, start_idx - 60):start_idx]
        if INLINE_ITEM_REF_REGEX.search(preceding):
            continue

        raw_item = match.group(1).upper()
        raw_title = match.group(2)
        candidates.append({
            "item": raw_item,
            "title": raw_title,
            "start": match.start(),
            "end": match.end(),
            "page": offset_to_page(match.start()),
        })

    if not candidates:
        return [Section(
            ticker=ticker.upper(),
            fiscal_year=fiscal_year,
            item="FULL",
            title="Complete Document",
            text=combined_text.strip(),
            page=1,
        )]

    # Two-Stage TOC Skipping
    body_start_cutoff = 0
    for i, cand in enumerate(candidates):
        if cand["item"] in ("1", "1A"):
            next_start = candidates[i + 1]["start"] if i + 1 < len(candidates) else len(combined_text)
            if (next_start - cand["end"]) > 1000:
                body_start_cutoff = cand["start"]
                break

    body_candidates = [c for c in candidates if c["start"] >= body_start_cutoff]
    if not body_candidates:
        body_candidates = candidates

    sections: list[Section] = []
    for i, cand in enumerate(body_candidates):
        start_pos = cand["end"]
        end_pos = body_candidates[i + 1]["start"] if i + 1 < len(body_candidates) else len(combined_text)
        section_text = combined_text[start_pos:end_pos].strip()

        if section_text:
            norm_title = normalize_item_title(cand["item"], cand["title"])
            sections.append(Section(
                ticker=ticker.upper(),
                fiscal_year=fiscal_year,
                item=cand["item"],
                title=norm_title,
                text=section_text,
                page=cand["page"],
            ))

    if not sections:
        sections.append(Section(
            ticker=ticker.upper(),
            fiscal_year=fiscal_year,
            item="FULL",
            title="Complete Document",
            text=combined_text.strip(),
            page=1,
        ))

    return sections


def parse_file(file_path: Path | str, ticker: str, fiscal_year: int) -> list[Section]:
    """Universal parser facade routing .htm/.html and .pdf files."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Filing file not found: {path}")

    suffix = path.suffix.lower()
    if suffix in (".htm", ".html"):
        content = path.read_text(encoding="utf-8", errors="replace")
        return extract_sections_from_html(content, ticker=ticker, fiscal_year=fiscal_year)
    elif suffix == ".pdf":
        return extract_sections_from_pdf(path, ticker=ticker, fiscal_year=fiscal_year)
    else:
        # Default try as text/html
        content = path.read_text(encoding="utf-8", errors="replace")
        return extract_sections_from_html(content, ticker=ticker, fiscal_year=fiscal_year)
