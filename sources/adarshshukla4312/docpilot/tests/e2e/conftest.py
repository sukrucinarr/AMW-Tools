"""
DocPilot E2E Test Suite Central Configuration and Fixture Engine
File: tests/e2e/conftest.py

Provides:
- Zero-network SEC EDGAR HTTP mock transport and rate-limit handlers.
- Deterministic OpenRouter LLM mock engine (completions, structured output, tool calls, SSE streaming).
- Synthetic 10-K HTML filing generators with tables, Item headings, TOC, and XBRL tags.
- Synthetic PDF filing generator with repeated headers/footers and hyphenation.
- Isolated temporary data and index fixtures (FAISS IndexFlatIP + chunks.jsonl + BM25Okapi).
- CLI runner harness for scripts/download_filings.py, scripts/build_index.py, scripts/ask.py.
- FastAPI TestClient and Server-Sent Events (SSE) stream parser.
- End-to-end agent test runner harness for real-world scenarios.
- Labs and theory test discovery isolation safeguards.
"""

import json
import os
import pickle
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Dict, Generator, List, Optional, Tuple, Union
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import numpy as np
import pytest

# ==============================================================================
# SECTION 1: LABS DISCOVERY SAFEGUARD
# ==============================================================================

def pytest_ignore_collect(collection_path, config):
    """Guarantees that files in labs/, theory/, or notes/ are never collected."""
    path_str = str(collection_path)
    if any(forbidden in path_str for forbidden in ("labs", "theory", "notes", ".agents")):
        return True
    return False


# ==============================================================================
# SECTION 2: SYNTHETIC DATA & SEC CONSTANTS
# ==============================================================================

MOCK_COMPANY_TICKERS = {
    "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
    "1": {"cik_str": 2488, "ticker": "AMD", "title": "ADVANCED MICRO DEVICES INC"},
    "2": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "3": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
    "4": {"cik_str": 1318605, "ticker": "TSLA", "title": "TESLA, INC."},
}

MOCK_SUBMISSIONS = {
    "0001045810": {
        "cik": "1045810",
        "name": "NVIDIA CORP",
        "tickers": ["NVDA"],
        "filings": {
            "recent": {
                "accessionNumber": ["0001045810-24-000029", "0001045810-23-000017"],
                "filingDate": ["2024-02-21", "2023-02-24"],
                "reportDate": ["2024-01-28", "2023-01-29"],
                "form": ["10-K", "10-K"],
                "primaryDocument": ["nvda-20240128.htm", "nvda-20230129.htm"],
            }
        },
    },
    "0000002488": {
        "cik": "2488",
        "name": "ADVANCED MICRO DEVICES INC",
        "tickers": ["AMD"],
        "filings": {
            "recent": {
                "accessionNumber": ["0000002488-24-000012"],
                "filingDate": ["2024-01-31"],
                "reportDate": ["2023-12-30"],
                "form": ["10-K"],
                "primaryDocument": ["amd-20231230.htm"],
            }
        },
    },
    "0000320193": {
        "cik": "320193",
        "name": "Apple Inc.",
        "tickers": ["AAPL"],
        "filings": {
            "recent": {
                "accessionNumber": ["0000320193-24-000106", "0000320193-23-000106"],
                "filingDate": ["2024-11-01", "2023-11-03"],
                "reportDate": ["2024-09-28", "2023-09-30"],
                "form": ["10-K", "10-K"],
                "primaryDocument": ["aapl-20240928.htm", "aapl-20230930.htm"],
            }
        },
    },
    "0000789019": {
        "cik": "789019",
        "name": "MICROSOFT CORP",
        "tickers": ["MSFT"],
        "filings": {
            "recent": {
                "accessionNumber": ["0000789019-24-000055"],
                "filingDate": ["2024-07-30"],
                "reportDate": ["2024-06-30"],
                "form": ["10-K"],
                "primaryDocument": ["msft-20240630.htm"],
            }
        },
    },
    "0001318605": {
        "cik": "1318605",
        "name": "TESLA, INC.",
        "tickers": ["TSLA"],
        "filings": {
            "recent": {
                "accessionNumber": ["0001318605-24-000008"],
                "filingDate": ["2024-01-29"],
                "reportDate": ["2023-12-31"],
                "form": ["10-K"],
                "primaryDocument": ["tsla-20231231.htm"],
            }
        },
    },
}


# ==============================================================================
# SECTION 3: SYNTHETIC 10-K HTML GENERATORS
# ==============================================================================

def generate_synthetic_nvda_html() -> str:
    """Generates synthetic 10-K HTML for NVIDIA CORP with TOC, XBRL, and tables."""
    return """<!DOCTYPE html>
<html>
<head>
    <title>NVIDIA CORP - Form 10-K Fiscal 2024</title>
</head>
<body>
    <!-- Hidden Inline XBRL Header -->
    <ix:header>
        <ix:hidden>
            <ix:nonNumeric name="dei:DocumentType">10-K</ix:nonNumeric>
            <ix:nonNumeric name="dei:EntityRegistrantName">NVIDIA CORPORATION</ix:nonNumeric>
        </ix:hidden>
    </ix:header>
    <div style="display:none;">SEC Confidential Tracking ID: NVDA-99812-2024</div>

    <!-- Table of Contents (Must be skipped by Item detector) -->
    <div id="toc">
        <h2>TABLE OF CONTENTS</h2>
        <p>Item 1. Business .................................................... 4</p>
        <p>Item 1A. Risk Factors ............................................... 12</p>
        <p>Item 7. Management's Discussion and Analysis (MD&amp;A) .............. 28</p>
        <p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk . 44</p>
        <p>Item 8. Financial Statements and Supplementary Data ................. 48</p>
    </div>

    <hr/>

    <!-- Real Section: Item 1 -->
    <h1>Item 1. Business.</h1>
    <p>
        NVIDIA pioneered accelerated computing to help solve the most challenging computational problems.
        Our computing platform powers advances in artificial intelligence, high performance computing,
        scientific simulation, and autonomous machines. The GPU was originally invented by NVIDIA in 1999.
        Today, our architecture includes Hopper, Blackwell, and CUDA parallel software programming model.
        We operate two primary reportable segments: Compute &amp; Networking and Graphics.
    </p>

    <!-- Real Section: Item 1A -->
    <h1>Item 1A. Risk Factors.</h1>
    <p>
        Our operations and financial results are subject to numerous risks and uncertainties.
        We depend extensively on independent foundries, primarily Taiwan Semiconductor Manufacturing
        Company Limited (TSMC), to manufacture our semiconductor wafers. Failure to obtain sufficient
        production capacity could severely harm our business. Additionally, our global operations
        are subject to export control regulations and geopolitical tensions.
    </p>

    <!-- Real Section: Item 7 (MD&A) with Financial Table -->
    <h1>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations.</h1>
    <p>
        Overview: Fiscal year 2024 was a transformative year for NVIDIA as accelerated computing reached
        the tipping point. Total revenue for fiscal year 2024 was $60,922 million, up 126% from $26,974 million
        in fiscal year 2023. This remarkable growth was driven primarily by our Data Center computing platform.
        Research and development expenses were $8,675 million for fiscal year 2024 compared to $7,339 million in fiscal 2023.
    </p>
    <p>
        The following table presents our revenue breakdown by specialized market segment:
    </p>
    <table>
        <thead>
            <tr>
                <th>Revenue by Market ($ in millions)</th>
                <th>Fiscal 2024</th>
                <th>Fiscal 2023</th>
                <th>Change ($)</th>
                <th>Change (%)</th>
            </tr>
        </thead>
        <tbody>
            <tr>
                <td>Data Center</td>
                <td>$ 47,525</td>
                <td>$ 15,005</td>
                <td>$ 32,520</td>
                <td>217 %</td>
            </tr>
            <tr>
                <td>Gaming</td>
                <td>$ 10,447</td>
                <td>$ 9,067</td>
                <td>$ 1,380</td>
                <td>15 %</td>
            </tr>
            <tr>
                <td>Professional Visualization</td>
                <td>$ 1,553</td>
                <td>$ 1,544</td>
                <td>$ 9</td>
                <td>1 %</td>
            </tr>
            <tr>
                <td>Automotive</td>
                <td>$ 1,091</td>
                <td>$ 903</td>
                <td>$ 188</td>
                <td>21 %</td>
            </tr>
            <tr>
                <td>Total Revenue</td>
                <td>$ 60,922</td>
                <td>$ 26,974</td>
                <td>$ 33,948</td>
                <td>126 %</td>
            </tr>
        </tbody>
    </table>
    <p>
        Data Center revenue increased 217% driven by demand for the NVIDIA HGX platform leveraging
        our Hopper architecture for large language models, generative AI engines, and enterprise cloud compute.
        Gross margin expanded to 72.7% compared to 56.9% in the prior fiscal year.
    </p>

    <!-- Real Section: Item 7A -->
    <h1>Item 7A. Quantitative and Qualitative Disclosures About Market Risk.</h1>
    <p>
        We are exposed to market risk related to changes in interest rates and foreign currency exchange rates.
        Our investment policy aims to preserve capital and provide liquidity without significantly increasing risk.
    </p>

    <!-- Real Section: Item 8 -->
    <h1>Item 8. Financial Statements and Supplementary Data.</h1>
    <p>
        Consolidated Statements of Income reflect Net Income of $29,760 million for fiscal year 2024,
        compared to $4,368 million for fiscal year 2023. Cash, cash equivalents and marketable securities
        totaled $25,984 million at January 28, 2024.
    </p>
</body>
</html>"""


def generate_synthetic_amd_html() -> str:
    """Generates synthetic 10-K HTML for AMD with Data Center and R&D table."""
    return """<!DOCTYPE html>
<html>
<head><title>ADVANCED MICRO DEVICES INC - Form 10-K 2024</title></head>
<body>
    <div id="toc">Item 1. Business .. 3 | Item 7. MD&A .. 25</div>
    <h1>Item 1. Business.</h1>
    <p>AMD is a global semiconductor company offering high-performance computing and graphics solutions.</p>
    <h1>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations.</h1>
    <p>Total net revenue was $22,680 million in 2024, compared to $21,137 million in 2023. Research and development expenses were $5,819 million in fiscal 2024 compared to $5,872 million in 2023.</p>
    <table>
        <thead>
            <tr><th>Segment Net Revenue ($ in millions)</th><th>2024</th><th>2023</th><th>Change (%)</th></tr>
        </thead>
        <tbody>
            <tr><td>Data Center</td><td>$ 11,540</td><td>$ 6,496</td><td>78 %</td></tr>
            <tr><td>Client</td><td>$ 4,800</td><td>$ 4,651</td><td>3 %</td></tr>
            <tr><td>Gaming</td><td>$ 2,540</td><td>$ 4,685</td><td>(46) %</td></tr>
            <tr><td>Embedded</td><td>$ 3,800</td><td>$ 5,305</td><td>(28) %</td></tr>
            <tr><td>Total Net Revenue</td><td>$ 22,680</td><td>$ 21,137</td><td>7 %</td></tr>
        </tbody>
    </table>
    <p>Research and development (R&D) expenses were $5,819 million in 2024 compared to $5,872 million in 2023.</p>
</body>
</html>"""


def generate_synthetic_msft_html() -> str:
    """Generates synthetic 10-K HTML for Microsoft with Intelligent Cloud and R&D."""
    return """<!DOCTYPE html>
<html>
<head><title>MICROSOFT CORP - Form 10-K 2024</title></head>
<body>
    <h1>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations.</h1>
    <p>Total revenue was $245,122 million for fiscal year 2024, compared to $211,915 million in fiscal year 2023.</p>
    <table>
        <thead>
            <tr><th>Segment Revenue ($ in millions)</th><th>FY 2024</th><th>FY 2023</th><th>Growth</th></tr>
        </thead>
        <tbody>
            <tr><td>Productivity and Business Processes</td><td>$ 69,274</td><td>$ 63,364</td><td>9 %</td></tr>
            <tr><td>Intelligent Cloud</td><td>$ 105,362</td><td>$ 87,907</td><td>20 %</td></tr>
            <tr><td>More Personal Computing</td><td>$ 62,382</td><td>$ 59,960</td><td>4 %</td></tr>
            <tr><td>Total Revenue</td><td>$ 245,122</td><td>$ 211,915</td><td>16 %</td></tr>
        </tbody>
    </table>
    <p>Microsoft's Intelligent Cloud revenue grew 20% to $105,362 million driven by Azure. Research and development spending grew from $27,195 million in fiscal 2023 to $29,510 million in fiscal 2024.</p>
</body>
</html>"""


def generate_synthetic_tsla_html() -> str:
    """Generates synthetic 10-K HTML for Tesla with Automotive Gross Margin table."""
    return """<!DOCTYPE html>
<html>
<head><title>TESLA, INC. - Form 10-K 2023</title></head>
<body>
    <h1>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations.</h1>
    <p>Total revenues were $96,773 million in 2023.</p>
    <table>
        <thead>
            <tr><th>Automotive Segment ($ in millions)</th><th>2023</th><th>2022</th></tr>
        </thead>
        <tbody>
            <tr><td>Total automotive revenues</td><td>$ 82,419</td><td>$ 71,462</td></tr>
            <tr><td>Total automotive cost of revenues</td><td>$ 65,121</td><td>$ 49,599</td></tr>
            <tr><td>Automotive gross profit</td><td>$ 17,298</td><td>$ 21,863</td></tr>
            <tr><td>Automotive gross margin</td><td>20.99 %</td><td>30.59 %</td></tr>
        </tbody>
    </table>
    <p>Total automotive revenues were $82,419 million in 2023 and automotive gross profit was $17,298 million, resulting in an automotive gross margin of approximately 20.99%.</p>
</body>
</html>"""


def generate_synthetic_aapl_html() -> str:
    """Generates synthetic 10-K HTML for Apple with supply chain risks and segment revenue."""
    return """<!DOCTYPE html>
<html>
<head><title>Apple Inc. - Form 10-K 2023</title></head>
<body>
    <h1>Item 1A. Risk Factors.</h1>
    <p>
        The Company's supply chain is highly concentrated in East Asia. Single-source manufacturing dependencies,
        geopolitical tensions, natural disasters, and logistics disruptions could materially adversely impact
        the Company's business, financial condition, and net sales.
    </p>
    <h1>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations.</h1>
    <p>Total net sales were $383,285 million in fiscal 2023, compared to $394,328 million in fiscal 2022.</p>
    <table>
        <thead>
            <tr><th>Product / Service Category ($ in millions)</th><th>2023</th><th>2022</th></tr>
        </thead>
        <tbody>
            <tr><td>iPhone</td><td>$ 200,583</td><td>$ 205,489</td></tr>
            <tr><td>Services</td><td>$ 85,200</td><td>$ 78,129</td></tr>
            <tr><td>Mac</td><td>$ 29,357</td><td>$ 40,177</td></tr>
            <tr><td>iPad</td><td>$ 28,300</td><td>$ 29,292</td></tr>
            <tr><td>Total Net Sales</td><td>$ 383,285</td><td>$ 394,328</td></tr>
        </tbody>
    </table>
    <p>Apple's Services segment revenue was $85,200 million in fiscal 2023, showing continued strong recurring growth.</p>
    <h1>Item 8. Financial Statements and Supplementary Data.</h1>
    <p>Consolidated Statements of Operations confirm Apple's total net sales in fiscal 2023 were $383,285 million.</p>
</body>
</html>"""


SYNTHETIC_FILINGS_MAP = {
    "NVDA": generate_synthetic_nvda_html(),
    "AMD": generate_synthetic_amd_html(),
    "MSFT": generate_synthetic_msft_html(),
    "TSLA": generate_synthetic_tsla_html(),
    "AAPL": generate_synthetic_aapl_html(),
}


def generate_synthetic_pdf(filepath: Path, ticker: str = "NVDA") -> Path:
    """Generates a minimal valid synthetic PDF with headers, footers, and financial content."""
    try:
        import fitz  # pymupdf
        doc = fitz.open()
        page1 = doc.new_page()
        page1.insert_text((50, 50), f"CONFIDENTIAL 10-K FILING - {ticker}\nPage 1\n\nItem 1. Business\n{ticker} Corporation business overview and corporate disclosures.\n\nItem 7. MD&A\nTotal reve-\nnue grew 126% to $60,922 million.\nCONFIDENTIAL FOOTER")
        page2 = doc.new_page()
        page2.insert_text((50, 50), f"CONFIDENTIAL 10-K FILING - {ticker}\nPage 2\n\nItem 7A. Market Risk\nInterest rate and currency exposures.\nCONFIDENTIAL FOOTER")
        doc.save(str(filepath))
        doc.close()
    except Exception:
        # Fallback to minimal PDF binary bytes if pymupdf not available
        minimal_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n4 0 obj\n<< /Length 55 >>\nstream\nBT /F1 12 Tf 100 700 Td (Item 1. Business for " + ticker.encode() + b") Tj ET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000216 00000 n \ntrailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n320\n%%EOF"
        filepath.write_bytes(minimal_pdf)
    return filepath


# ==============================================================================
# SECTION 4: SEC EDGAR MOCK HTTP TRANSPORT
# ==============================================================================

class MockSecTransport(httpx.BaseTransport):
    """Zero-network MockTransport intercepting SEC EDGAR requests."""

    def __init__(self, status_overrides: Optional[Dict[str, int]] = None, fail_user_agent: bool = True):
        self.status_overrides = status_overrides or {}
        self.fail_user_agent = fail_user_agent
        self.call_history: List[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.call_history.append(request)
        url_str = str(request.url)

        # 1. Enforce SEC User-Agent requirement
        user_agent = request.headers.get("User-Agent", "").strip()
        if self.fail_user_agent and (not user_agent or "@" not in user_agent):
            return httpx.Response(
                400,
                text="SEC Fair Access Policy: User-Agent must declare company and contact email.",
            )

        # 2. Check status overrides (e.g., simulating HTTP 429 Too Many Requests)
        for pattern, status_code in self.status_overrides.items():
            if pattern in url_str:
                return httpx.Response(status_code, text=f"Simulated HTTP {status_code} Error")

        # 3. company_tickers.json
        if "company_tickers.json" in url_str:
            return httpx.Response(200, json=MOCK_COMPANY_TICKERS)

        # 4. submissions/CIK*.json
        if "/submissions/CIK" in url_str:
            for cik_key, sub_data in MOCK_SUBMISSIONS.items():
                if cik_key in url_str:
                    return httpx.Response(200, json=sub_data)
            return httpx.Response(404, text=f"CIK not found in mock: {url_str}")

        # 5. Document download Archives/edgar/data/...
        if "/Archives/edgar/data/" in url_str:
            for ticker, html_content in SYNTHETIC_FILINGS_MAP.items():
                if ticker.lower() in url_str.lower():
                    return httpx.Response(
                        200,
                        text=html_content,
                        headers={"Content-Type": "text/html; charset=utf-8"},
                    )
            # Default fallback HTML
            return httpx.Response(
                200,
                text=SYNTHETIC_FILINGS_MAP["NVDA"],
                headers={"Content-Type": "text/html; charset=utf-8"},
            )

        return httpx.Response(404, text=f"Unhandled mock SEC URL: {url_str}")


@pytest.fixture
def mock_sec_edgar(monkeypatch) -> MockSecTransport:
    """Pytest fixture replacing httpx.Client and AsyncClient transports for SEC calls."""
    transport = MockSecTransport()

    original_client_init = httpx.Client.__init__
    def patched_client_init(self, *args, **kwargs):
        kwargs["transport"] = transport
        original_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", patched_client_init)
    return transport


# ==============================================================================
# SECTION 5: OPENROUTER LLM MOCK ENGINE
# ==============================================================================

class MockAIMessage:
    """Mock for LangChain AIMessage with tool calls and metadata."""
    def __init__(self, content: str = "", tool_calls: Optional[List[Dict[str, Any]]] = None):
        self.content = content
        self.tool_calls = tool_calls or []
        self.response_metadata = {
            "token_usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
            "model_name": "openai/gpt-4o-mini",
        }


class MockAIMessageChunk:
    """Mock for streaming AIMessageChunk."""
    def __init__(self, content: str = ""):
        self.content = content


class MockChatOpenAI:
    """High-fidelity mock for ChatOpenAI supporting invocation, tools, and streaming."""

    def __init__(self, model: str = "openai/gpt-4o-mini", temperature: float = 0.0, **kwargs):
        self.model = model
        self.temperature = temperature
        self.tools = []
        self.structured_schema = None
        self.call_count = 0
        self.openai_api_base = "https://openrouter.ai/api/v1"

    def bind_tools(self, tools: List[Any], **kwargs):
        mock_bound = MockChatOpenAI(model=self.model, temperature=self.temperature)
        mock_bound.tools = tools
        return mock_bound

    def with_structured_output(self, schema: Any, **kwargs):
        mock_structured = MockChatOpenAI(model=self.model, temperature=self.temperature)
        mock_structured.structured_schema = schema
        return mock_structured

    def invoke(self, messages: Any, **kwargs) -> Any:
        self.call_count += 1
        prompt_text = str(messages)

        # Handle structured output requests
        if self.structured_schema is not None:
            schema_name = getattr(self.structured_schema, "__name__", "")
            if "Plan" in schema_name or "SubQuery" in schema_name:
                mock_plan = MagicMock()
                mock_plan.is_rag_needed = True
                subq1 = MagicMock(query="NVIDIA revenue 2024", ticker="NVDA", fiscal_year=2024)
                subq2 = MagicMock(query="AMD revenue 2024", ticker="AMD", fiscal_year=2024)
                mock_plan.sub_queries = [subq1, subq2]
                return mock_plan
            elif "Grade" in schema_name:
                mock_grades = MagicMock()
                mock_grades.grades = [
                    MagicMock(chunk_id="NVDA-2024-7-0001", relevant=True, reason="Revenue data found"),
                    MagicMock(chunk_id="AMD-2024-7-0001", relevant=True, reason="Segment net revenue found"),
                ]
                return mock_grades
            elif "Grounded" in schema_name:
                mock_grounded = MagicMock(is_grounded=True, reason="Claims strictly supported by cited passages.")
                return mock_grounded
            else:
                return MagicMock()

        # Handle calculator tool calling if bound
        if self.tools and ("percent" in prompt_text.lower() or "margin" in prompt_text.lower() or "calculate" in prompt_text.lower()) and self.call_count == 1:
            if "tesla" in prompt_text.lower() or "tsla" in prompt_text.lower():
                return MockAIMessage(
                    content="",
                    tool_calls=[{
                        "name": "calculator",
                        "args": {"expression": "17298 / 82419 * 100"},
                        "id": "call_calc_tsla_001",
                    }],
                )
            else:
                return MockAIMessage(
                    content="",
                    tool_calls=[{
                        "name": "calculator",
                        "args": {"expression": "(8675 - 5819) / 5819 * 100"},
                        "id": "call_calc_001",
                    }],
                )

        # Refusal check
        if any(term in prompt_text.lower() for term in ("favourite food", "favorite food", "food")):
            return MockAIMessage(content="I couldn't find this in the filings.")

        # Math tool response continuation
        if self.call_count > 1 and ("49.08" in prompt_text or "20.98" in prompt_text or "20.99" in prompt_text):
            if "tesla" in prompt_text.lower() or "tsla" in prompt_text.lower():
                return MockAIMessage(
                    content="Tesla's automotive gross margin in fiscal 2023 was approximately 20.99% [TSLA-2023-7-0001], derived from automotive revenues of $82,419 million and automotive gross profit of $17,298 million."
                )
            else:
                return MockAIMessage(
                    content="In fiscal 2024, NVIDIA R&D expense was $8,675 million [NVDA-2024-7-0001] compared to AMD R&D expense of $5,819 million [AMD-2024-7-0001], representing a 49.1% percentage difference."
                )

        # Default cited financial answer
        if "apple" in prompt_text.lower() or "aapl" in prompt_text.lower():
            if "service" in prompt_text.lower():
                return MockAIMessage(
                    content="In fiscal 2023, Apple's Services segment revenue was $85,200 million [AAPL-2023-1A-0001]."
                )
            return MockAIMessage(
                content="Apple's total net sales in fiscal 2023 were $383,285 million [AAPL-2023-1A-0001]."
            )
        elif "microsoft" in prompt_text.lower() or "msft" in prompt_text.lower() or "cloud" in prompt_text.lower():
            return MockAIMessage(
                content="Microsoft's Intelligent Cloud revenue grew 20% to $105,362 million in fiscal 2024 [MSFT-2024-7-0001]."
            )
        elif "amd" in prompt_text.lower():
            return MockAIMessage(
                content="In fiscal 2023, AMD Data Center segment net revenue was $6,496 million [AMD-2024-7-0001]."
            )

        return MockAIMessage(
            content="In fiscal 2024, NVIDIA reported total revenue of $60,922 million, representing 126% growth [NVDA-2024-7-0001]. Data Center revenue was $47,525 million [NVDA-2024-7-0002]."
        )

    async def ainvoke(self, messages: Any, **kwargs) -> Any:
        return self.invoke(messages, **kwargs)

    def stream(self, messages: Any, **kwargs) -> Generator[MockAIMessageChunk, None, None]:
        text_res = self.invoke(messages, **kwargs).content
        words = text_res.split(" ")
        for w in words:
            yield MockAIMessageChunk(content=w + " ")

    async def astream(self, messages: Any, **kwargs) -> AsyncGenerator[MockAIMessageChunk, None]:
        for chunk in self.stream(messages, **kwargs):
            yield chunk


@pytest.fixture
def mock_openrouter_llm(monkeypatch) -> MockChatOpenAI:
    """Replaces docpilot.llm.get_llm with MockChatOpenAI."""
    mock_llm_inst = MockChatOpenAI()
    try:
        monkeypatch.setattr("docpilot.llm.get_llm", lambda *a, **kw: mock_llm_inst, raising=False)
    except Exception:
        pass
    return mock_llm_inst


class MockOpenRouterTransport(httpx.BaseTransport):
    """Zero-network MockTransport intercepting OpenRouter LLM completions."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "openrouter.ai/api/v1/chat/completions" not in url_str:
            return httpx.Response(404, text=f"Unhandled URL: {url_str}")

        # Enforce API Key presence
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return httpx.Response(401, json={"error": {"message": "Missing API key"}})

        try:
            req_body = json.loads(request.content.decode("utf-8"))
        except Exception:
            req_body = {}
        messages = req_body.get("messages", [])
        tools = req_body.get("tools", [])
        prompt_text = " ".join(m.get("content", "") for m in messages if isinstance(m.get("content"), str))

        # 1. Calculator Tool Calling (when tools are bound and prompt requires calculation)
        if tools and any(kw in prompt_text.lower() for kw in ("calculate", "percentage difference", "gross margin", "ratio")):
            if "tesla" in prompt_text.lower() or "tsla" in prompt_text.lower():
                expr = "17298 / 82419 * 100"
            else:
                expr = "(8675 - 5819) / 5819 * 100"
            resp_data = {
                "id": "chatcmpl-test-tool",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_calc_001",
                            "type": "function",
                            "function": {"name": "calculator", "arguments": json.dumps({"expression": expr})}
                        }]
                    },
                    "finish_reason": "tool_calls"
                }],
                "usage": {"prompt_tokens": 150, "completion_tokens": 35, "total_tokens": 185}
            }
            return httpx.Response(200, json=resp_data)

        # 2. Refusal Scenario (Unanswerable Question)
        if any(term in prompt_text.lower() for term in ("favourite food", "favorite food", "food")):
            resp_data = {
                "id": "chatcmpl-test-refusal",
                "object": "chat.completion",
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "I couldn't find this in the filings."},
                    "finish_reason": "stop"
                }],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}
            }
            return httpx.Response(200, json=resp_data)

        # 3. Standard Financial Extraction Response
        content = "In fiscal 2024, NVIDIA research and development expenses were $8,675 million [NVDA-2024-7-0001], while AMD research and development expenses were $5,819 million [AMD-2024-7-0001]."
        resp_data = {
            "id": "chatcmpl-test-std",
            "object": "chat.completion",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop"
            }],
            "usage": {"prompt_tokens": 200, "completion_tokens": 45, "total_tokens": 245}
        }
        return httpx.Response(200, json=resp_data)


@pytest.fixture
def mock_openrouter_transport(monkeypatch) -> MockOpenRouterTransport:
    """Fixture providing zero-network mock transport for OpenRouter HTTP API."""
    transport = MockOpenRouterTransport()
    return transport


# ==============================================================================
# SECTION 6: ISOLATED TEMPORARY RAW CORPORA & INDEX FIXTURES
# ==============================================================================

@dataclass
class MockChunk:
    chunk_id: str
    text: str
    ticker: str
    company: str
    fiscal_year: int
    item: str
    section_title: str
    source_url: str
    page: Optional[int] = None


@pytest.fixture
def synthetic_raw_dir(tmp_path: Path) -> Path:
    """Sets up a temporary data/raw directory populated with 5 10-K filings and manifest.json."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    manifest_entries = []
    for ticker, html_text in SYNTHETIC_FILINGS_MAP.items():
        filename = f"{ticker}_2024_10K.htm"
        filepath = raw_dir / filename
        filepath.write_text(html_text, encoding="utf-8")
        manifest_entries.append({
            "ticker": ticker,
            "company_name": f"{ticker} Corporation",
            "cik": 1000000 + hash(ticker) % 100000,
            "fiscal_year": 2024,
            "filing_date": "2024-02-15",
            "report_date": "2024-01-31",
            "accession_number": f"0000000000-24-{ticker}",
            "primary_document": filename,
            "source_url": f"https://www.sec.gov/Archives/edgar/data/mock/{filename}",
            "file_path": str(filepath),
        })

    manifest_path = raw_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_entries, indent=2), encoding="utf-8")
    return raw_dir


@pytest.fixture
def mock_index_dir(tmp_path: Path) -> Path:
    """Sets up a mock data/index directory with FAISS IndexFlatIP, chunks.jsonl, and bm25.pkl."""
    index_dir = tmp_path / "data" / "index"
    index_dir.mkdir(parents=True, exist_ok=True)

    # 1. Create realistic chunks
    chunks = [
        MockChunk(
            chunk_id="NVDA-2024-7-0001",
            text="Total revenue for fiscal 2024 was $60,922 million, up 126% from $26,974 million. Research and development expenses were $8,675 million. Data Center revenue was $47,525 million.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="Management's Discussion and Analysis",
            source_url="https://www.sec.gov/Archives/nvda-2024.htm",
        ),
        MockChunk(
            chunk_id="NVDA-2024-7-0002",
            text="Gaming revenue was $10,447 million in fiscal 2024. Gross margin expanded to 72.7%.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="Management's Discussion and Analysis",
            source_url="https://www.sec.gov/Archives/nvda-2024.htm",
        ),
        MockChunk(
            chunk_id="AMD-2024-7-0001",
            text="In 2024, AMD Data Center segment net revenue was $11,540 million, up 78% compared to $6,496 million in 2023. Research and development expenses were $5,819 million in fiscal 2024.",
            ticker="AMD",
            company="ADVANCED MICRO DEVICES INC",
            fiscal_year=2024,
            item="7",
            section_title="Management's Discussion and Analysis",
            source_url="https://www.sec.gov/Archives/amd-2024.htm",
        ),
        MockChunk(
            chunk_id="MSFT-2024-7-0001",
            text="Microsoft Intelligent Cloud revenue grew 20% to $105,362 million. Total revenue was $245,122 million. Research and development spending was $29,510 million.",
            ticker="MSFT",
            company="MICROSOFT CORP",
            fiscal_year=2024,
            item="7",
            section_title="Management's Discussion and Analysis",
            source_url="https://www.sec.gov/Archives/msft-2024.htm",
        ),
        MockChunk(
            chunk_id="TSLA-2023-7-0001",
            text="Total automotive revenues were $82,419 million in 2023. Total automotive cost of revenues was $65,121 million. Automotive gross profit was $17,298 million, resulting in an automotive gross margin of approximately 20.99%.",
            ticker="TSLA",
            company="TESLA, INC.",
            fiscal_year=2023,
            item="7",
            section_title="Management's Discussion and Analysis",
            source_url="https://www.sec.gov/Archives/tsla-2023.htm",
        ),
        MockChunk(
            chunk_id="AAPL-2023-1A-0001",
            text="The Company's supply chain is highly concentrated in Asia. Single-source manufacturing dependencies and component shortages present operational risks. Total net sales were $383,285 million and Services segment revenue was $85,200 million.",
            ticker="AAPL",
            company="Apple Inc.",
            fiscal_year=2023,
            item="1A",
            section_title="Risk Factors",
            source_url="https://www.sec.gov/Archives/aapl-2023.htm",
        ),
    ]

    # 2. Write chunks.jsonl
    chunks_file = index_dir / "chunks.jsonl"
    with open(chunks_file, "w", encoding="utf-8") as f:
        for chk in chunks:
            f.write(json.dumps(asdict(chk)) + "\n")

    # 3. Write FAISS IndexFlatIP(384)
    dim = 384
    try:
        import faiss
        index = faiss.IndexFlatIP(dim)
        np.random.seed(42)
        vectors = np.random.randn(len(chunks), dim).astype("float32")
        faiss.normalize_L2(vectors)
        index.add(vectors)
        faiss.write_index(index, str(index_dir / "faiss.index"))
    except ImportError:
        (index_dir / "faiss.index").write_bytes(b"MOCK_FAISS_INDEX_BINARY_DATA")

    # 4. Write bm25.pkl
    bm25_state = {
        "k1": 1.5,
        "b": 0.75,
        "avgdl": 30.0,
        "doc_count": len(chunks),
        "doc_lengths": [30] * len(chunks),
        "inverted_index": {
            "revenue": [(0, 2), (1, 1), (2, 2), (3, 2), (4, 1), (5, 1)],
            "data": [(0, 1), (2, 1)],
            "center": [(0, 1), (2, 1)],
            "research": [(0, 1), (2, 1), (3, 1)],
            "development": [(0, 1), (2, 1), (3, 1)],
            "margin": [(1, 1), (4, 2)],
            "automotive": [(4, 3)],
            "cloud": [(3, 1)],
            "intelligent": [(3, 1)],
            "supply": [(5, 1)],
            "chain": [(5, 1)],
            "services": [(5, 1)],
            "apple": [(5, 1)],
            "tesla": [(4, 1)],
            "nvidia": [(0, 1), (1, 1)],
            "amd": [(2, 1)],
        },
        "idf": {
            "revenue": 0.5,
            "data": 1.2,
            "center": 1.2,
            "research": 1.1,
            "development": 1.1,
            "margin": 1.2,
            "automotive": 1.8,
            "cloud": 1.8,
            "intelligent": 1.8,
            "supply": 1.8,
            "chain": 1.8,
            "services": 1.8,
            "apple": 1.8,
            "tesla": 1.8,
            "nvidia": 1.5,
            "amd": 1.8,
        },
    }
    with open(index_dir / "bm25.pkl", "wb") as f:
        pickle.dump(bm25_state, f)

    return index_dir


# ==============================================================================
# SECTION 7: CLI EXECUTION HARNESS
# ==============================================================================

@pytest.fixture
def cli_runner():
    """Harness to execute DocPilot CLI scripts in a subprocess."""
    def _run(script_rel_path: str, args: List[str], extra_env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
        project_root = Path(__file__).resolve().parent.parent.parent
        script_full_path = project_root / script_rel_path

        env = os.environ.copy()
        env["SEC_USER_AGENT"] = "DocPilot-Test/1.0 (test@docpilot.org)"
        env["OPENROUTER_API_KEY"] = "mock-test-key-docpilot"
        env["OPENROUTER_MODEL"] = "openai/gpt-4o-mini"
        env["PYTHONPATH"] = str(project_root)
        if extra_env:
            env.update(extra_env)

        if not script_full_path.exists():
            raise FileNotFoundError(f"CLI script does not exist on disk: {script_full_path}")

        return subprocess.run(
            [sys.executable, str(script_full_path)] + args,
            capture_output=True,
            text=True,
            cwd=str(project_root),
            env=env,
            timeout=30,
        )
    return _run


# ==============================================================================
# SECTION 8: FASTAPI CLIENT & SSE STREAM PARSER
# ==============================================================================

def parse_sse_events(raw_sse_text: str) -> List[Tuple[str, Dict[str, Any]]]:
    """Parses raw text/event-stream into a list of (event_type, parsed_json_data)."""
    events = []
    current_event = "message"
    for line in raw_sse_text.strip().split("\n"):
        line = line.strip()
        if not line:
            current_event = "message"
            continue
        if line.startswith("event:"):
            current_event = line.replace("event:", "").strip()
        elif line.startswith("data:"):
            data_str = line.replace("data:", "").strip()
            try:
                data_json = json.loads(data_str)
            except json.JSONDecodeError:
                data_json = {"raw": data_str}
            events.append((current_event, data_json))
    return events


@pytest.fixture
def api_test_client(mock_index_dir: Path, mock_openrouter_llm, monkeypatch):
    """Provides genuine FastAPI TestClient; raises ImportError if M4 pending."""
    from fastapi.testclient import TestClient
    from docpilot.api.main import app
    from docpilot.config import settings

    monkeypatch.setattr(settings, "INDEX_DIR", mock_index_dir)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "mock-test-key")
    monkeypatch.setattr(settings, "SEC_USER_AGENT", "DocPilot-Test/1.0 (test@docpilot.org)")
    return TestClient(app)


# ==============================================================================
# SECTION 9: GENUINE MODULE FIXTURE BINDINGS & CONTRACT FIXTURES
# ==============================================================================

@pytest.fixture
def test_settings(tmp_path: Path, monkeypatch):
    """Provides a genuine docpilot.config.Settings instance isolated in tmp_path."""
    from docpilot.config import Settings
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        DATA_DIR=data_dir,
        RAW_DIR=data_dir / "raw",
        INDEX_DIR=data_dir / "index",
        SEC_USER_AGENT="DocPilot-Test/1.0 (test@docpilot.org)",
        OPENROUTER_API_KEY="mock-test-key",
    )
    monkeypatch.setattr("docpilot.config.settings", settings)
    return settings


@pytest.fixture
def edgar_client(mock_sec_edgar, test_settings):
    """Provides a genuine docpilot.ingest.edgar.EdgarClient."""
    from docpilot.ingest.edgar import EdgarClient
    return EdgarClient(user_agent=test_settings.SEC_USER_AGENT)


@pytest.fixture
def sample_html_section():
    """Provides a genuine Section parsed from synthetic NVDA HTML."""
    from docpilot.ingest.parse import clean_html, extract_sections_from_html
    html = generate_synthetic_nvda_html()
    cleaned = clean_html(html)
    sections = extract_sections_from_html(cleaned, ticker="NVDA", fiscal_year=2024)
    item7_sec = next(s for s in sections if s.item == "7")
    return item7_sec


@pytest.fixture
def sample_chunks(sample_html_section):
    """Provides genuine Chunk instances chunked from real parsed sections."""
    from docpilot.ingest.chunking import chunk_sections
    return chunk_sections([sample_html_section], chunk_size=1000, chunk_overlap=150)


@pytest.fixture
def retriever(mock_index_dir: Path):
    """Provides genuine Retriever instance; raises ImportError if M2 pending."""
    from docpilot.retrieval.retriever import Retriever
    return Retriever(index_dir=mock_index_dir)


@pytest.fixture
def ast_calculator():
    """Provides genuine AST calculator function; raises ImportError if M3 pending."""
    from docpilot.agent.calculator import evaluate_expression
    return evaluate_expression


@pytest.fixture
def agent_runner(retriever, mock_openrouter_llm):
    """Provides compiled LangGraph agent graph; raises ImportError if M3 pending."""
    from docpilot.agent.graph import create_agent_graph
    return create_agent_graph(index_dir=retriever.index_dir)

