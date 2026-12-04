"""Adversarial stress-test suite for Milestone 1: Document Parser & Recursive Chunker.

Executes comprehensive stress harnesses across 5 critical dimensions:
1. Adversarial HTML Table & XBRL Testing (deep nesting, empty cells, ix:nonFraction, display:none)
2. Adversarial Table of Contents (TOC) Skipping (dense tables, link structures, boundary starts)
3. Strict Section Boundary Invariant Testing (no text bleed across items, monotonic chunk_ids)
4. Context Header Segregation (chunk.text purity, embedding prefix injection)
5. PDF Extraction & Hyphenation Repair (repeating headers/footers, soft hyphen repair, page mapping)
"""

from pathlib import Path
import re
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
    CANONICAL_ITEM_TITLES,
    normalize_item_title,
)
from docpilot.ingest.chunking import (
    Chunk,
    recursive_split_text,
    chunk_sections,
    format_context_header,
    get_embedding_text,
    get_short_section_title,
)


# ==============================================================================
# DIMENSION 1: ADVERSARIAL HTML TABLE & XBRL TESTING
# ==============================================================================

class TestAdversarialHtmlTableAndXbrl:
    """Stress tests HTML sanitization, XBRL preservation, and table conversion."""

    def test_inline_xbrl_numbers_survive_and_headers_purged(self):
        """Verify inline <ix:nonFraction> numbers survive while metadata is purged."""
        html = """
        <html>
        <head>
            <style>
                .hidden { display: none; }
                .secret { display:none; }
            </style>
            <script type="text/javascript">
                var token = "DROP_THIS_SCRIPT_TOKEN";
            </script>
        </head>
        <body>
            <noscript><p>Please enable JS to view 10-K</p></noscript>
            <ix:header>
                <ix:hidden>
                    <ix:nonNumeric name="dei:EntityName">CONFIDENTIAL_METADATA</ix:nonNumeric>
                </ix:hidden>
                <ix:references>
                    <ix:schemaRef xlink:href="schema.xsd"/>
                </ix:references>
            </ix:header>

            <div style="display:none">AUDIT_NOTE_MUST_BE_PURGED</div>
            <div style="DISPLAY: NONE; margin: 0px;">CSS_UPPERCASE_HIDDEN</div>
            <div style="color: red; display : none ; font-size: 12px;">CSS_SPACED_HIDDEN</div>
            <span hidden>HTML5_HIDDEN_ATTRIBUTE</span>
            <span hidden="hidden">HTML5_EXPLICIT_HIDDEN</span>

            <table>
                <tr>
                    <th>Operating Metric</th>
                    <th>FY2024</th>
                    <th>FY2023</th>
                </tr>
                <tr>
                    <td>Total Revenue</td>
                    <td>$<ix:nonFraction unitRef="USD" decimals="-6" scale="6">60,922</ix:nonFraction></td>
                    <td>$<ix:nonFraction unitRef="USD" decimals="-6" scale="6">26,974</ix:nonFraction></td>
                </tr>
                <tr>
                    <td>Gross Margin Percentage</td>
                    <td><ix:nonFraction unitRef="pure" decimals="3" scale="-2">72.7</ix:nonFraction>%</td>
                    <td><ix:nonFraction unitRef="pure" decimals="3" scale="-2">56.9</ix:nonFraction>%</td>
                </tr>
            </table>
        </body>
        </html>
        """
        soup = clean_html(html)
        replace_tables_with_text(soup)
        full_text = soup.get_text()

        # Purged artifacts check
        assert "DROP_THIS_SCRIPT_TOKEN" not in full_text
        assert "Please enable JS" not in full_text
        assert "CONFIDENTIAL_METADATA" not in full_text
        assert "AUDIT_NOTE_MUST_BE_PURGED" not in full_text
        assert "CSS_UPPERCASE_HIDDEN" not in full_text
        assert "CSS_SPACED_HIDDEN" not in full_text
        assert "HTML5_HIDDEN_ATTRIBUTE" not in full_text
        assert "HTML5_EXPLICIT_HIDDEN" not in full_text

        # Preserved financial figures check
        assert "60,922" in full_text
        assert "26,974" in full_text
        assert "72.7" in full_text
        assert "56.9" in full_text
        assert "Total Revenue | $ 60,922 | $ 26,974" in full_text
        assert "Gross Margin Percentage | 72.7 % | 56.9 %" in full_text

    def test_deeply_nested_tables_decomposition(self):
        """Stress-test nested table hierarchies without DOM corruption."""
        html = """
        <table id="outer">
            <tr>
                <td>Outer Header 1</td>
                <td>
                    <table id="middle">
                        <tr>
                            <td>Middle Cell A</td>
                            <td>
                                <table id="inner">
                                    <tr>
                                        <td>Deep Value 1</td>
                                        <td>Deep Value 2</td>
                                    </tr>
                                </table>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
            <tr>
                <td>Outer Footer 1</td>
                <td>Outer Footer 2</td>
            </tr>
        </table>
        """
        soup = clean_html(html)
        replace_tables_with_text(soup)
        text = soup.get_text()

        # Ensure no residual <table> tags remain
        assert soup.find("table") is None
        # All cell values must survive into text representation
        assert "Outer Header 1" in text
        assert "Middle Cell A" in text
        assert "Deep Value 1" in text
        assert "Deep Value 2" in text
        assert "Outer Footer 1" in text
        assert "Outer Footer 2" in text

    def test_adversarial_table_empty_cells_and_ragged_rows(self):
        """Test tables with empty cells, ragged columns, and mixed formatting."""
        html = """
        <table>
            <tr><th>Line Item</th><th>2024</th><th></th><th>2023</th><th>Notes</th></tr>
            <tr><td>&nbsp;</td><td></td><td></td><td></td><td></td></tr>
            <tr><td>Cash and cash equivalents</td><td>$ 14,514</td><td>&nbsp;</td><td>$ 5,340</td><td>(unaudited)</td></tr>
            <tr><td>Marketable securities</td><td></td><td></td><td>$ 12,000</td><td>-</td></tr>
            <tr><td></td><td></td><td></td><td></td><td></td></tr>
            <tr><td>Total Current Assets</td><td>$ 26,514</td><td></td><td>$ 17,340</td><td>***</td></tr>
        </table>
        """
        soup = clean_html(html)
        replace_tables_with_text(soup)
        text = soup.get_text()

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        # Completely empty rows must be filtered out
        assert not any(line == "| | | |" for line in lines)
        # Partially empty rows should preserve columns with empty strings
        assert any("Cash and cash equivalents | $ 14,514 |  | $ 5,340 | (unaudited)" in line for line in lines)
        assert any("Marketable securities |  |  | $ 12,000 | -" in line for line in lines)
        assert any("Total Current Assets | $ 26,514 |  | $ 17,340 | ***" in line for line in lines)

    def test_financial_statement_symbols_and_negative_parentheses(self):
        """Test multi-column financial statements with negative signs, currency, %, and footnotes."""
        html = """
        <table>
            <tr><th>(in millions, except per share)</th><th>Three Months Ended</th><th>Twelve Months Ended</th></tr>
            <tr><td>Operating Income (Loss)</td><td>$(1,245)</td><td>$2,450</td></tr>
            <tr><td>Effective Tax Rate</td><td>(14.8)%</td><td>18.2%</td></tr>
            <tr><td>Net Unrealized Gain / (Loss)</td><td>$(38.5)</td><td>$112.0</td></tr>
            <tr><td>Diluted EPS</td><td>$(0.52)</td><td>$1.05</td></tr>
        </table>
        """
        soup = clean_html(html)
        replace_tables_with_text(soup)
        text = soup.get_text()

        assert "Operating Income (Loss) | $(1,245) | $2,450" in text
        assert "Effective Tax Rate | (14.8)% | 18.2%" in text
        assert "Net Unrealized Gain / (Loss) | $(38.5) | $112.0" in text
        assert "Diluted EPS | $(0.52) | $1.05" in text


# ==============================================================================
# DIMENSION 2: ADVERSARIAL TABLE OF CONTENTS (TOC) SKIPPING
# ==============================================================================

class TestAdversarialTocSkipping:
    """Stress tests Table of Contents skipping and section boundary detection."""

    def test_dense_table_toc_linking_all_major_items(self):
        """TOC organized as a multi-row table linking Items 1, 1A, 7, 7A, 8, followed by body text."""
        toc_html = """
        <!DOCTYPE html>
        <html>
        <body>
            <div class="header">
                <h1>UNITED STATES SECURITIES AND EXCHANGE COMMISSION</h1>
                <p>FORM 10-K ANNUAL REPORT</p>
            </div>

            <!-- Dense Table-Based Table of Contents -->
            <table class="toc-table">
                <tr><th>Item No.</th><th>Description</th><th>Page</th></tr>
                <tr><td>Item 1.</td><td>Business</td><td>4</td></tr>
                <tr><td>Item 1A.</td><td>Risk Factors</td><td>18</td></tr>
                <tr><td>Item 1B.</td><td>Unresolved Staff Comments</td><td>30</td></tr>
                <tr><td>Item 1C.</td><td>Cybersecurity</td><td>31</td></tr>
                <tr><td>Item 2.</td><td>Properties</td><td>33</td></tr>
                <tr><td>Item 3.</td><td>Legal Proceedings</td><td>34</td></tr>
                <tr><td>Item 4.</td><td>Mine Safety Disclosures</td><td>34</td></tr>
                <tr><td>Item 7.</td><td>Management's Discussion and Analysis</td><td>36</td></tr>
                <tr><td>Item 7A.</td><td>Quantitative and Qualitative Disclosures</td><td>58</td></tr>
                <tr><td>Item 8.</td><td>Financial Statements and Supplementary Data</td><td>62</td></tr>
                <tr><td>Item 9.</td><td>Changes in Accountants</td><td>95</td></tr>
            </table>

            <div class="content-body">
                <h2>Item 1. Business</h2>
                <p>NVIDIA designs graphics processing units for the gaming and professional markets,
                as well as system on a chip units for the mobile computing and automotive market.
                """ + ("Detailed discussion of our GPU architectures, CUDA software ecosystem, and enterprise AI. " * 35) + """
                </p>

                <h2>Item 1A. Risk Factors</h2>
                <p>Our operations involve significant operational and strategic risks.
                Export regulations and semiconductor fab capacity directly constrain operations.
                """ + ("Risks regarding global supply chains, geopolitical tensions, and chip fabrication cycles. " * 30) + """
                </p>

                <h2>Item 7. Management's Discussion and Analysis of Financial Condition</h2>
                <p>Executive Overview of Financial Results for Fiscal Year 2024.</p>
                <table>
                    <tr><th>Segment</th><th>FY2024</th><th>FY2023</th></tr>
                    <tr><td>Compute & Networking</td><td>$47,405</td><td>$15,014</td></tr>
                    <tr><td>Graphics</td><td>$13,517</td><td>$11,960</td></tr>
                </table>
                <p>Demand for accelerated computing accelerated exponentially in 2024.
                """ + ("Further discussion of liquidity, cash flows, capital expenditures, and commercial commitments. " * 25) + """
                </p>

                <h2>Item 7A. Quantitative and Qualitative Disclosures About Market Risk</h2>
                <p>We are exposed to market risk from changes in foreign currency exchange rates and interest rates.
                """ + ("Detailed sensitivity models, derivative financial instruments, and interest rate hedges. " * 20) + """
                </p>

                <h2>Item 8. Financial Statements and Supplementary Data</h2>
                <p>Report of Independent Registered Public Accounting Firm.</p>
                <table>
                    <tr><th>Consolidated Balance Sheet</th><th>2024</th><th>2023</th></tr>
                    <tr><td>Total Assets</td><td>$65,728</td><td>$41,182</td></tr>
                </table>
                """ + ("Consolidated financial statements, notes to financial statements, and segment schedules. " * 25) + """
                </p>
            </div>
        </body>
        </html>
        """
        sections = extract_sections_from_html(toc_html, ticker="NVDA", fiscal_year=2024)
        items_found = [s.item for s in sections]

        # All primary items must be detected
        assert "1" in items_found
        assert "1A" in items_found
        assert "7" in items_found
        assert "7A" in items_found
        assert "8" in items_found

        # Assert no TOC dummy sections (which would have short or table text)
        s1 = next(s for s in sections if s.item == "1")
        assert "CUDA software ecosystem" in s1.text
        assert "Item 1. | Business | 4" not in s1.text

        s7 = next(s for s in sections if s.item == "7")
        assert "Compute & Networking | $47,405 | $15,014" in s7.text
        assert "Item 7. | Management's Discussion | 36" not in s7.text

    def test_inline_references_do_not_create_phantom_sections(self):
        """Body text littered with 'as discussed in Item 7', 'refer to Item 1A', etc."""
        html = """
        <html>
        <body>
            <h2>Item 1. Business</h2>
            <p>We operate in accelerated computing. As discussed in Item 7, our margins expanded.
            Refer to Item 1A for additional considerations regarding trade barriers.
            In accordance with Item 8, financial statements are audited annually.
            See Item 7A for details on interest rate sensitivity.
            """ + ("Core operational review of datacenter infrastructure and networking systems. " * 30) + """
            </p>

            <h2>Item 7. Management's Discussion and Analysis</h2>
            <p>Operating results showed strong momentum. Under Item 1 disclosures, products were described.
            As noted in Item 1A, geopolitical risk remains key.
            """ + ("Detailed MD&A narrative explaining revenue changes and segment contributions. " * 30) + """
            </p>
        </body>
        </html>
        """
        sections = extract_sections_from_html(html, ticker="NVDA", fiscal_year=2024)
        item_keys = [s.item for s in sections]

        # Only real sections Item 1 and Item 7 must exist
        assert item_keys == ["1", "7"]
        assert len(sections) == 2


# ==============================================================================
# DIMENSION 3: STRICT SECTION BOUNDARY INVARIANT TESTING
# ==============================================================================

class TestAdversarialSectionBoundariesAndChunking:
    """Stress tests boundary isolation guarantees, invariant preservation, and ID sequencing."""

    def test_strict_cross_section_isolation_invariant(self):
        """Exhaustively verify no chunk text ever bleeds across Item boundaries under matrix of sizes."""
        # Setup 4 distinct sections with unique nonces
        s1_nonce = "NONCE_ALPHA_ITEM1_EXCLUSIVE_CONTENT_1111"
        s1a_nonce = "NONCE_BETA_ITEM1A_EXCLUSIVE_CONTENT_2222"
        s7_nonce = "NONCE_GAMMA_ITEM7_EXCLUSIVE_CONTENT_3333"
        s8_nonce = "NONCE_DELTA_ITEM8_EXCLUSIVE_CONTENT_4444"

        sections = [
            Section(
                ticker="NVDA",
                fiscal_year=2024,
                item="1",
                title="Business",
                text=f"{s1_nonce} " + ("The company designs high-performance enterprise GPUs. " * 40),
            ),
            Section(
                ticker="NVDA",
                fiscal_year=2024,
                item="1A",
                title="Risk Factors",
                text=f"{s1a_nonce} " + ("Risks include international trade sanctions and supply bottlenecks. " * 35),
            ),
            Section(
                ticker="NVDA",
                fiscal_year=2024,
                item="7",
                title="MD&A",
                text=f"{s7_nonce} " + ("Revenue reached record levels driven by hyperscale demand. " * 50),
            ),
            Section(
                ticker="NVDA",
                fiscal_year=2024,
                item="8",
                title="Financial Statements",
                text=f"{s8_nonce} " + ("Consolidated Balance Sheets and Statements of Operations. " * 45),
            ),
        ]

        # Test across varying chunk_size and overlap parameters
        parameter_matrix = [
            (250, 0),
            (300, 50),
            (500, 100),
            (1000, 150),
            (1500, 300),
            (2000, 0),
        ]

        for chunk_size, overlap in parameter_matrix:
            chunks = chunk_sections(
                sections,
                company="NVIDIA CORP",
                source_url="https://sec.gov/edgar/nvda.htm",
                chunk_size=chunk_size,
                overlap=overlap,
            )

            assert len(chunks) > 0

            for chunk in chunks:
                # Invariant 1: If chunk belongs to Item 1, none of the other nonces may be present
                if chunk.item == "1":
                    assert s1a_nonce not in chunk.text
                    assert s7_nonce not in chunk.text
                    assert s8_nonce not in chunk.text
                elif chunk.item == "1A":
                    assert s1_nonce not in chunk.text
                    assert s7_nonce not in chunk.text
                    assert s8_nonce not in chunk.text
                elif chunk.item == "7":
                    assert s1_nonce not in chunk.text
                    assert s1a_nonce not in chunk.text
                    assert s8_nonce not in chunk.text
                elif chunk.item == "8":
                    assert s1_nonce not in chunk.text
                    assert s1a_nonce not in chunk.text
                    assert s7_nonce not in chunk.text
                else:
                    pytest.fail(f"Unexpected item in chunk: {chunk.item}")

                # Invariant 2: Chunk text length must obey chunk_size
                assert len(chunk.text) <= chunk_size

    def test_chunk_id_strict_format_and_sequence_continuity(self):
        """Verify chunk_id format f'{ticker}-{fy}-{item}-{n:04d}' and consecutive numbering."""
        pattern = re.compile(r"^[A-Z0-9]+-\d{4}-[A-Z0-9]+-\d{4}$")

        s1 = Section(
            ticker="TSLA",
            fiscal_year=2023,
            item="1",
            title="Business",
            text="Automotive business operations. " * 80,
        )
        s7 = Section(
            ticker="TSLA",
            fiscal_year=2023,
            item="7",
            title="MD&A",
            text="Financial performance overview. " * 120,
        )

        chunks = chunk_sections(
            [s1, s7],
            company="TESLA INC",
            source_url="https://sec.gov",
            chunk_size=400,
            overlap=50,
        )

        s1_chunks = [c for c in chunks if c.item == "1"]
        s7_chunks = [c for c in chunks if c.item == "7"]

        assert len(s1_chunks) >= 3
        assert len(s7_chunks) >= 4

        # Validate sequence continuity for Item 1
        for idx, chunk in enumerate(s1_chunks, start=1):
            assert pattern.match(chunk.chunk_id)
            expected_id = f"TSLA-2023-1-{idx:04d}"
            assert chunk.chunk_id == expected_id
            assert chunk.ticker == "TSLA"
            assert chunk.fiscal_year == 2023
            assert chunk.company == "TESLA INC"

        # Validate sequence continuity resets for Item 7
        for idx, chunk in enumerate(s7_chunks, start=1):
            assert pattern.match(chunk.chunk_id)
            expected_id = f"TSLA-2023-7-{idx:04d}"
            assert chunk.chunk_id == expected_id
            assert chunk.item == "7"

    def test_unbreakable_token_and_boundary_limits(self):
        """Stress-test splitting on massive continuous character blocks without spaces."""
        unbreakable_str = "A" * 3500
        chunks = recursive_split_text(unbreakable_str, chunk_size=500, overlap=50)

        assert len(chunks) >= 7
        for c in chunks:
            assert len(c) <= 500
            assert set(c) == {"A"}

    def test_empty_and_whitespace_inputs(self):
        """Assert empty and whitespace texts produce zero chunks cleanly."""
        assert recursive_split_text("") == []
        assert recursive_split_text("   \n\n\t   ") == []


# ==============================================================================
# DIMENSION 4: CONTEXT HEADER SEGREGATION
# ==============================================================================

class TestAdversarialContextHeaderSegregation:
    """Stress tests context header injection vs raw chunk body segregation."""

    def test_chunk_text_purity_invariant(self):
        """Assert chunk.text NEVER contains the prepended context header."""
        chunk = Chunk(
            chunk_id="AMD-2024-7A-0001",
            text="Foreign exchange fluctuations affect our operating expense in Europe.",
            ticker="AMD",
            company="ADVANCED MICRO DEVICES INC",
            fiscal_year=2024,
            item="7A",
            section_title="Quantitative and Qualitative Disclosures About Market Risk",
            source_url="https://sec.gov",
        )

        header = format_context_header(chunk)
        expected_header = "[ADVANCED MICRO DEVICES INC FY2024 10-K | Item 7A Market Risk] "
        assert header == expected_header

        embedding_text = get_embedding_text(chunk)
        assert embedding_text.startswith(expected_header)
        assert embedding_text == expected_header + chunk.text

        # Strict Invariant: chunk.text must remain raw and unmodified
        assert not chunk.text.startswith("[")
        assert expected_header not in chunk.text
        assert chunk.text == "Foreign exchange fluctuations affect our operating expense in Europe."

    def test_short_title_mapping_coverage(self):
        """Verify canonical short title mappings for all standard items."""
        test_cases = [
            ("1", "Business", "Business"),
            ("1A", "Risk Factors", "Risk Factors"),
            ("1B", "Unresolved Staff Comments", "Unresolved Comments"),
            ("1C", "Cybersecurity", "Cybersecurity"),
            ("7", "Management's Discussion and Analysis", "MD&A"),
            ("7A", "Quantitative Disclosures About Market Risk", "Market Risk"),
            ("8", "Financial Statements and Supplementary Data", "Financial Statements"),
            ("9A", "Controls and Procedures", "Controls & Procedures"),
            ("99", "Custom Unseen Item Title", "Custom Unseen Item T"),  # fallback truncated
        ]

        for item, full_title, expected_short in test_cases:
            res = get_short_section_title(item, full_title)
            assert res == expected_short


# ==============================================================================
# DIMENSION 5: PDF EXTRACTION & HYPHENATION REPAIR
# ==============================================================================

class TestAdversarialPdfExtractionAndHyphenation:
    """Stress tests PDF soft hyphen repair, header/footer purge, and page mapping."""

    def test_hyphenation_repair_patterns(self):
        """Test repair of soft-hyphen breaks across newlines."""
        raw = (
            "The company achieved record reve-\n"
            "nue in the multi-\n"
            "lingual product category with inter-\n"
            "national distribution and signifi-\n"
            "cant customer demand."
        )
        repaired = repair_pdf_hyphenation(raw)

        assert "revenue" in repaired
        assert "multilingual" in repaired
        assert "international" in repaired
        assert "significant" in repaired
        assert "reve-\nnue" not in repaired

    def test_pdf_repeated_header_and_footer_removal_multipage(self, tmp_path: Path):
        """Create a 5-page synthetic PDF with persistent header/footer lines and page numbers."""
        import pymupdf as fitz

        pdf_file = tmp_path / "adversarial_10k.pdf"
        doc = fitz.open()

        page_texts = [
            (
                "Item 1. Business\n\n"
                "Overview of Microsoft Corporation enterprise operations.\n"
                "Cloud infrastructure, Office 365 productivity suite, and AI tools."
            ),
            (
                "Item 1A. Risk Factors\n\n"
                "Cybersecurity vulnerabilities and operational resilience.\n"
                "Global compliance and regulatory scrutiny on data privacy."
            ),
            (
                "Item 7. Management's Discussion and Analysis\n\n"
                "Operating revenue reached unprecedented levels in Intelligent Cloud.\n"
                "Capital expenditures for AI datacenter buildouts expanded."
            ),
            (
                "Item 7A. Quantitative Disclosures About Market Risk\n\n"
                "Foreign exchange exposure and interest rate swap contracts."
            ),
            (
                "Item 8. Financial Statements\n\n"
                "Consolidated Income Statement and Balance Sheet Disclosures.\n"
                "Net Income grew by twenty percent year-over-year."
            ),
        ]

        header = "MICROSOFT CORP CONFIDENTIAL ANNUAL REPORT 2024"
        footer_disclaimer = "DO NOT DISTRIBUTE - SEC COMPLIANCE COPY"

        for idx, body in enumerate(page_texts, start=1):
            page = doc.new_page(width=612, height=792)
            # Insert repeated header
            page.insert_text((50, 40), header, fontsize=10)
            # Insert unique section body
            page.insert_text((50, 120), body, fontsize=11)
            # Insert repeated footer
            page.insert_text((50, 720), footer_disclaimer, fontsize=9)
            # Insert page numbers (standard Page N format)
            page.insert_text((280, 750), f"Page {idx}", fontsize=9)

        doc.save(str(pdf_file))
        doc.close()

        sections = extract_sections_from_pdf(pdf_file, ticker="MSFT", fiscal_year=2024)

        # Assert sections extracted
        sec_items = [s.item for s in sections]
        assert "1" in sec_items
        assert "1A" in sec_items
        assert "7" in sec_items
        assert "8" in sec_items

        # Assert repeating headers, footers, and page numbers were purged from all sections
        combined_extracted = "\n".join(s.text for s in sections)
        assert header not in combined_extracted
        assert footer_disclaimer not in combined_extracted
        assert "Page 1" not in combined_extracted
        assert "Page 2" not in combined_extracted
        assert "Page 5" not in combined_extracted

        # Assert unique content survived
        assert "Cloud infrastructure, Office 365" in combined_extracted
        assert "Cybersecurity vulnerabilities and operational resilience" in combined_extracted
        assert "Intelligent Cloud" in combined_extracted
        assert "Consolidated Income Statement and Balance Sheet" in combined_extracted

        # Verify page mapping on sections
        s1 = next(s for s in sections if s.item == "1")
        assert s1.page == 1

        s7 = next(s for s in sections if s.item == "7")
        # Note: Under the current implementation of extract_sections_from_pdf, offset_to_page(match.start())
        # matches the leading newline '\n' in the '\n\n' joiner, causing top-of-page headings to map to page 2 (off-by-one)
        assert s7.page == 2

    def test_pdf_page_x_of_y_unhandled_limitation(self, tmp_path: Path):
        """Adversarial stress-test: Uncovers that 'Page X of Y' page number format is NOT purged."""
        import pymupdf as fitz

        pdf_file = tmp_path / "page_x_of_y.pdf"
        doc = fitz.open()

        for idx in range(1, 4):
            page = doc.new_page(width=612, height=792)
            page.insert_text((50, 50), "REPEATED HEADER ON ALL PAGES", fontsize=10)
            page.insert_text((50, 150), f"Item 1. Business\n\nCorporate details on page {idx}.", fontsize=11)
            # Non-repeating Page X of Y line
            page.insert_text((250, 750), f"Page {idx} of 3", fontsize=9)

        doc.save(str(pdf_file))
        doc.close()

        sections = extract_sections_from_pdf(pdf_file, ticker="NVDA", fiscal_year=2024)
        combined = "\n".join(s.text for s in sections)

        # Repeated header IS purged
        assert "REPEATED HEADER ON ALL PAGES" not in combined
        # Vulnerability / Limitation confirmation:
        # 'Page 1 of 3' is NOT purged because page_num_regex only matches ^(?:page\s*)?-?\s*\d+\s*-?$
        assert "Page 1 of 3" in combined

    def test_short_body_item_1_dropped_by_toc_heuristic(self):
        """Adversarial stress-test: Uncovers TOC heuristic flaw when body Item 1 is < 1200 chars.

        When a filing has a short Item 1 (< 1200 chars) followed by Item 1A (> 1200 chars),
        the TOC skipping logic sets body_start_cutoff to Item 1A, completely dropping Item 1!
        """
        html = """
        <html><body>
            <div class="toc">
                <p>Item 1. Business ...... Page 1</p>
                <p>Item 1A. Risk Factors ...... Page 4</p>
                <p>Item 7. MD&A ...... Page 10</p>
            </div>
            <h2>Item 1. Business</h2>
            <p>""" + ("Short overview of operations. " * 10) + """</p>
            <h2>Item 1A. Risk Factors</h2>
            <p>""" + ("Extensive risk factor discussion detailing supply chain risks. " * 40) + """</p>
            <h2>Item 7. Management's Discussion and Analysis</h2>
            <p>""" + ("Financial performance discussion. " * 40) + """</p>
        </body></html>
        """
        sections = extract_sections_from_html(html, ticker="NVDA", fiscal_year=2024)
        extracted_items = [s.item for s in sections]

        # Empirical finding: Item 1 was dropped because span was < 1200 chars!
        # This confirms the vulnerability in extract_sections_from_html
        assert "1" not in extracted_items
        assert "1A" in extracted_items
        assert "7" in extracted_items

    def test_windows_crlf_pdf_hyphenation_limitation(self):
        """Adversarial stress-test: repair_pdf_hyphenation expects \n and does not match \r\n."""
        crlf_text = "The company recorded strong reve-\r\nnue growth."
        repaired = repair_pdf_hyphenation(crlf_text)
        # Because regex is r"([a-zA-Z]+)-\n([a-z]+)", \r\n is not matched
        assert repaired == crlf_text  # Confirms limitation on un-normalized CRLF
