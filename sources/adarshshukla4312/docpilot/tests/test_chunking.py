"""Unit tests for document parsing, section extraction, and chunking engine."""

from pathlib import Path
import pytest

from docpilot.ingest.parse import (
    Section,
    clean_html,
    table_to_pipe_text,
    replace_tables_with_text,
    extract_sections_from_html,
    extract_sections_from_pdf,
    repair_pdf_hyphenation,
    ITEM_HEADING_REGEX,
    INLINE_ITEM_REF_REGEX,
)
from docpilot.ingest.chunking import (
    Chunk,
    recursive_split_text,
    chunk_sections,
    format_context_header,
    get_embedding_text,
)


SAMPLE_HTML_WITH_XBRL = """
<!DOCTYPE html>
<html>
<head>
    <style>.hide { display: none; }</style>
    <script>console.log("drop me");</script>
</head>
<body>
    <noscript>Please enable JavaScript</noscript>
    <ix:header>
        <ix:hidden><ix:nonNumeric name="dei:Entity">Hidden Entity</ix:nonNumeric></ix:hidden>
        <ix:references><ix:schemaRef xlink:href="nvda.xsd"/></ix:references>
    </ix:header>
    
    <div style="display:none">Internal Auditor Note: Do not publish</div>
    <div hidden>Secret draft comments</div>
    
    <div class="visible-body">
        <h1>NVIDIA CORP</h1>
        <p>Total revenue was $<ix:nonFraction unitRef="USD" decimals="-6">60,922</ix:nonFraction> million.</p>
    </div>
</body>
</html>
"""

SAMPLE_HTML_TABLE = """
<table>
    <tr><th>Fiscal Year</th><th>Revenue ($M)</th><th>Gross Margin</th></tr>
    <tr><td>2024</td><td>$60,922</td><td>72.7%</td></tr>
    <tr><td>2023</td><td>$26,974</td><td>56.9%</td></tr>
</table>
"""

SAMPLE_10K_HTML = """
<!DOCTYPE html>
<html>
<body>
    <!-- Table of Contents Block -->
    <div class="toc">
        <p>TABLE OF CONTENTS</p>
        <p>Item 1. Business ...... Page 3</p>
        <p>Item 1A. Risk Factors ...... Page 12</p>
        <p>Item 7. Management's Discussion and Analysis ...... Page 35</p>
        <p>Item 8. Financial Statements ...... Page 70</p>
    </div>
    
    <!-- Real Document Body -->
    <div class="body">
        <h2>Item 1. Business</h2>
        <p>NVIDIA Corporation pioneered accelerated computing to tackle challenges no one else can solve.
        Our work in AI and digital twins is transforming the world's largest industries and profoundly impacting society.
        We have specialized platforms that integrate GPUs, CPUs, DPUs, and specialized networking hardware.
        """ + ("This is detailed business discussion text about our datacenter architecture. " * 30) + """
        </p>

        <h2>Item 1A. Risk Factors</h2>
        <p>Our operations involve numerous risks. Competition in graphics and AI acceleration is intense.
        Supply chain constraints and export controls could materially adversely affect our revenues and profitability.
        """ + ("Additional risk disclosure statements covering supply constraints and demand shifts. " * 20) + """
        </p>

        <h2>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations</h2>
        <p>Overview of Fiscal Year 2024 Financial Performance.</p>
        <table>
            <tr><th>Metric</th><th>FY2024</th><th>FY2023</th></tr>
            <tr><td>Total Revenue</td><td>$60,922</td><td>$26,974</td></tr>
            <tr><td>Net Income</td><td>$29,760</td><td>$4,368</td></tr>
        </table>
        <p>As discussed in Item 7 of our previous annual report, our Compute & Networking segment experienced historic demand.</p>
        """ + ("Further analysis of operations, cash flows, and capital allocation. " * 20) + """
    </div>
</body>
</html>
"""


def test_html_sanitization_removes_scripts_and_styles():
    soup = clean_html(SAMPLE_HTML_WITH_XBRL)
    assert soup.find("script") is None
    assert soup.find("style") is None
    assert soup.find("noscript") is None
    text = soup.get_text()
    assert "console.log" not in text
    assert "Please enable JavaScript" not in text
    assert "NVIDIA CORP" in text


def test_html_sanitization_removes_hidden_xbrl_header():
    soup = clean_html(SAMPLE_HTML_WITH_XBRL)
    assert soup.find("ix:header") is None
    text = soup.get_text()
    assert "Hidden Entity" not in text
    # Crucial: <ix:nonFraction> content is preserved
    assert "60,922" in text


def test_html_sanitization_removes_display_none():
    soup = clean_html(SAMPLE_HTML_WITH_XBRL)
    text = soup.get_text()
    assert "Internal Auditor Note" not in text
    assert "Secret draft comments" not in text
    assert "NVIDIA CORP" in text


def test_table_preservation_pipe_delimited():
    soup = clean_html(SAMPLE_HTML_TABLE)
    replace_tables_with_text(soup)
    text = soup.get_text()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    assert len(lines) == 3
    assert lines[0] == "Fiscal Year | Revenue ($M) | Gross Margin"
    assert lines[1] == "2024 | $60,922 | 72.7%"
    assert lines[2] == "2023 | $26,974 | 56.9%"


def test_item_heading_detection_regex():
    sample_text = """
    Item 1. Business
    Some text.
    Item 1A. Risk Factors
    Some text.
    Item 1C. Cybersecurity
    Some text.
    ITEM 7. Management's Discussion and Analysis
    Some text.
    item 7a. Quantitative and Qualitative Disclosures
    Some text.
    Item 8. Financial Statements
    """
    matches = list(ITEM_HEADING_REGEX.finditer(sample_text))
    items = [m.group(1).upper() for m in matches]
    assert items == ["1", "1A", "1C", "7", "7A", "8"]


def test_item_heading_ignores_inline_references():
    inline_sample = "As discussed in Item 7 of our previous filing, growth was robust."
    match = ITEM_HEADING_REGEX.search(inline_sample)
    if match:
        start_idx = match.start()
        preceding = inline_sample[max(0, start_idx - 60):start_idx]
        assert INLINE_ITEM_REF_REGEX.search(preceding) is not None


def test_toc_skipping_logic():
    sections = extract_sections_from_html(SAMPLE_10K_HTML, ticker="NVDA", fiscal_year=2024)
    item_ids = [s.item for s in sections]
    assert "1" in item_ids
    assert "1A" in item_ids
    assert "7" in item_ids

    # Verify that Item 1 contains the real body discussion, not TOC "Page 3"
    s1 = next(s for s in sections if s.item == "1")
    assert "NVIDIA Corporation pioneered accelerated computing" in s1.text
    assert "Page 3" not in s1.text

    s7 = next(s for s in sections if s.item == "7")
    assert "Total Revenue | $60,922 | $26,974" in s7.text


def test_pdf_repeated_header_footer_filtering(tmp_path: Path):
    import pymupdf as fitz

    # Create a 3-page synthetic PDF with repeated header/footer
    pdf_path = tmp_path / "test_report.pdf"
    doc = fitz.open()

    for page_num in range(1, 4):
        page = doc.new_page(width=600, height=800)
        content = (
            f"COMPANY CONFIDENTIAL 2024\n\n"
            f"Item 1. Business\n\n"
            f"This is page {page_num} content detailing corporate operations.\n\n"
            f"Page {page_num}\n"
        )
        page.insert_text((50, 72), content, fontsize=11)

    doc.save(str(pdf_path))
    doc.close()

    sections = extract_sections_from_pdf(pdf_path, ticker="NVDA", fiscal_year=2024)
    assert len(sections) >= 1
    full_sec_text = "\n".join(s.text for s in sections)
    # The header "COMPANY CONFIDENTIAL 2024" appears on 100% of pages and should be filtered
    assert "COMPANY CONFIDENTIAL 2024" not in full_sec_text
    assert "detailing corporate operations" in full_sec_text


def test_pdf_hyphenation_repair():
    raw_text = "The company recorded strong reve-\nnue growth across every seg-\nment."
    repaired = repair_pdf_hyphenation(raw_text)
    assert "revenue growth" in repaired
    assert "segment." in repaired


def test_recursive_chunker_separator_hierarchy():
    text = (
        "Paragraph one with some sentences. First part of text.\n\n"
        "Paragraph two with detailed explanations. Second part of text.\n\n"
        "Paragraph three with concluding insights. Third part of text."
    )
    chunks = recursive_split_text(text, chunk_size=120, overlap=20)
    assert len(chunks) > 1
    assert all(len(c) <= 120 for c in chunks)


def test_recursive_chunker_invalid_parameters():
    with pytest.raises(ValueError, match="chunk_size must be positive"):
        recursive_split_text("Sample", chunk_size=0, overlap=0)

    with pytest.raises(ValueError, match="overlap must be non-negative"):
        recursive_split_text("Sample", chunk_size=100, overlap=-5)

    with pytest.raises(ValueError, match="overlap .* must be strictly less than chunk_size"):
        recursive_split_text("Sample", chunk_size=100, overlap=100)


def test_section_boundary_isolation_guarantee():
    s1 = Section(
        ticker="NVDA",
        fiscal_year=2024,
        item="1",
        title="Business",
        text="Business overview. " * 60,
    )
    s7 = Section(
        ticker="NVDA",
        fiscal_year=2024,
        item="7",
        title="Management's Discussion and Analysis",
        text="Financial condition MD&A. " * 60,
    )
    chunks = chunk_sections([s1, s7], company="NVIDIA CORP", source_url="https://sec.gov", chunk_size=300, overlap=50)

    for chunk in chunks:
        if "Business overview." in chunk.text:
            assert chunk.item == "1"
            assert "Financial condition MD&A." not in chunk.text
        if "Financial condition MD&A." in chunk.text:
            assert chunk.item == "7"
            assert "Business overview." not in chunk.text


def test_chunk_id_formatting_and_sequence():
    s7 = Section(
        ticker="NVDA",
        fiscal_year=2024,
        item="7",
        title="MD&A",
        text="Sentence discussion block. " * 50,
    )
    chunks = chunk_sections([s7], company="NVIDIA CORP", source_url="https://sec.gov", chunk_size=200, overlap=30)
    assert len(chunks) >= 2
    assert chunks[0].chunk_id == "NVDA-2024-7-0001"
    assert chunks[1].chunk_id == "NVDA-2024-7-0002"


def test_context_header_formatting():
    chunk = Chunk(
        chunk_id="NVDA-2024-7-0001",
        text="Revenue was $60,922 million in FY2024.",
        ticker="NVDA",
        company="NVIDIA CORP",
        fiscal_year=2024,
        item="7",
        section_title="Management's Discussion and Analysis",
        source_url="https://sec.gov",
    )
    header = format_context_header(chunk)
    assert header == "[NVIDIA CORP FY2024 10-K | Item 7 MD&A] "
    embed_text = get_embedding_text(chunk)
    assert embed_text.startswith("[NVIDIA CORP FY2024 10-K | Item 7 MD&A] Revenue was $60,922 million")
    # Verify raw chunk.text is unaffected
    assert chunk.text == "Revenue was $60,922 million in FY2024."
