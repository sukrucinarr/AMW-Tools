"""Unit and mock tests for SEC EDGAR ingestion engine."""

import json
from pathlib import Path
import time
import pytest
import httpx

from docpilot.ingest.edgar import (
    EdgarClient,
    SecUserAgentMissingError,
    EdgarDownloadError,
    RateLimiter,
    derive_fiscal_year,
    load_manifest,
    update_manifest,
    FilingMetadata,
)
from scripts.download_filings import main as cli_main


MOCK_TICKERS_DATA = {
    "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
    "1": {"cik_str": 2488, "ticker": "AMD", "title": "ADVANCED MICRO DEVICES INC"},
    "2": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "3": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
    "4": {"cik_str": 1318605, "ticker": "TSLA", "title": "TESLA, INC."},
}

MOCK_NVDA_SUBMISSIONS = {
    "cik": "0001045810",
    "name": "NVIDIA CORP",
    "filings": {
        "recent": {
            "accessionNumber": [
                "0001045810-24-000029",
                "0001045810-23-000065",
                "0001045810-23-000017",
            ],
            "filingDate": ["2024-02-21", "2023-08-28", "2023-02-24"],
            "reportDate": ["2024-01-28", "2023-07-30", "2023-01-29"],
            "form": ["10-K", "10-Q", "10-K"],
            "primaryDocument": ["nvda-20240128.htm", "nvda-20230730.htm", "nvda-20230129.htm"],
        }
    },
}

MOCK_HTML_CONTENT = b"<html><body>Item 7. Total revenue was $60,922 million.</body></html>"


def make_mock_transport(status_code: int = 200, retry_after: str | None = None, fail_count: int = 0):
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "company_tickers.json" in url_str:
            return httpx.Response(200, json=MOCK_TICKERS_DATA)
        elif "CIK0001045810.json" in url_str:
            return httpx.Response(200, json=MOCK_NVDA_SUBMISSIONS)
        elif "Archives/edgar/data" in url_str:
            attempts["count"] += 1
            if attempts["count"] <= fail_count:
                headers = {}
                if retry_after:
                    headers["Retry-After"] = retry_after
                return httpx.Response(status_code, headers=headers)
            return httpx.Response(200, content=MOCK_HTML_CONTENT)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_missing_user_agent_raises_error():
    with pytest.raises(SecUserAgentMissingError) as exc_info:
        EdgarClient(user_agent="")
    assert "SEC_USER_AGENT environment variable is required" in str(exc_info.value)


def test_none_user_agent_raises_error(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(SecUserAgentMissingError) as exc_info:
        EdgarClient(user_agent=None)
    assert "SEC_USER_AGENT environment variable is required" in str(exc_info.value)


def test_resolve_cik_success():
    client = httpx.Client(transport=make_mock_transport())
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        cik, title = edgar.resolve_ticker("NVDA")
        assert cik == 1045810
        assert title == "NVIDIA CORP"

        cik_aapl, title_aapl = edgar.resolve_ticker("AAPL")
        assert cik_aapl == 320193


def test_resolve_cik_case_insensitivity():
    client = httpx.Client(transport=make_mock_transport())
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        cik1, _ = edgar.resolve_ticker("nvda")
        cik2, _ = edgar.resolve_ticker("NVDA")
        cik3, _ = edgar.resolve_ticker("NvDa")
        assert cik1 == cik2 == cik3 == 1045810


def test_resolve_cik_unknown_ticker():
    client = httpx.Client(transport=make_mock_transport())
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        with pytest.raises(ValueError, match="not found in SEC company directory"):
            edgar.resolve_ticker("UNKNOWN_TICKER_XYZ")


def test_get_recent_10k_metadata_filters_forms():
    client = httpx.Client(transport=make_mock_transport())
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        filings = edgar.get_recent_10k_metadata("NVDA", years=2)
        assert len(filings) == 2
        # Verify 10-Q was skipped
        assert filings[0]["accession_number"] == "0001045810-24-000029"
        assert filings[0]["fiscal_year"] == 2024
        assert filings[1]["accession_number"] == "0001045810-23-000017"
        assert filings[1]["fiscal_year"] == 2023


def test_fiscal_year_derivation():
    assert derive_fiscal_year("2024-01-28") == 2024
    assert derive_fiscal_year("2024-09-28") == 2024
    assert derive_fiscal_year("2024-06-30") == 2024
    assert derive_fiscal_year("2023-12-30") == 2023
    assert derive_fiscal_year("", "2024-02-21") == 2024
    with pytest.raises(ValueError):
        derive_fiscal_year("", "")


def test_archive_url_construction(tmp_path: Path):
    transport = make_mock_transport()
    client = httpx.Client(transport=transport)
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        filing_info = {
            "ticker": "NVDA",
            "company_name": "NVIDIA CORP",
            "cik": 1045810,
            "fiscal_year": 2024,
            "filing_date": "2024-02-21",
            "report_date": "2024-01-28",
            "accession_number": "0001045810-24-000029",
            "primary_document": "nvda-20240128.htm",
        }
        record = edgar.download_filing(filing_info, output_dir=tmp_path)
        expected_url = "https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128.htm"
        assert record.source_url == expected_url


def test_rate_limiter_pacing():
    limiter = RateLimiter(requests_per_second=100.0, min_interval=0.05)
    start = time.monotonic()
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()
    elapsed = time.monotonic() - start
    assert elapsed >= 0.09


def test_retry_backoff_on_429(tmp_path: Path):
    # Fail once with 429, then succeed
    transport = make_mock_transport(status_code=429, retry_after="1", fail_count=1)
    client = httpx.Client(transport=transport)
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client, min_interval=0.01) as edgar:
        filing_info = {
            "ticker": "NVDA",
            "company_name": "NVIDIA CORP",
            "cik": 1045810,
            "fiscal_year": 2024,
            "filing_date": "2024-02-21",
            "report_date": "2024-01-28",
            "accession_number": "0001045810-24-000029",
            "primary_document": "nvda-20240128.htm",
        }
        record = edgar.download_filing(filing_info, output_dir=tmp_path)
        assert Path(record.file_path).exists()


def test_retry_exhaustion_raises(tmp_path: Path):
    # Fail persistently with 500
    transport = make_mock_transport(status_code=500, fail_count=10)
    client = httpx.Client(transport=transport)
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client, min_interval=0.01) as edgar:
        filing_info = {
            "ticker": "NVDA",
            "company_name": "NVIDIA CORP",
            "cik": 1045810,
            "fiscal_year": 2024,
            "filing_date": "2024-02-21",
            "report_date": "2024-01-28",
            "accession_number": "0001045810-24-000029",
            "primary_document": "nvda-20240128.htm",
        }
        with pytest.raises(EdgarDownloadError):
            edgar.download_filing(filing_info, output_dir=tmp_path)


def test_download_filing_and_manifest_merge(tmp_path: Path):
    transport = make_mock_transport()
    client = httpx.Client(transport=transport)
    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        filings = edgar.get_recent_10k_metadata("NVDA", years=1)
        record = edgar.download_filing(filings[0], output_dir=tmp_path)

        assert Path(record.file_path).exists()
        assert Path(record.file_path).read_bytes() == MOCK_HTML_CONTENT

        manifest_path = tmp_path / "manifest.json"
        manifest = update_manifest(manifest_path, [record])
        assert len(manifest) == 1
        assert manifest[0]["ticker"] == "NVDA"
        assert manifest[0]["fiscal_year"] == 2024
        assert manifest[0]["company_name"] == "NVIDIA CORP"
        assert manifest[0]["source_url"].startswith("https://www.sec.gov/Archives/edgar/data/1045810/")

        # Verify load_manifest returns the saved data
        loaded = load_manifest(manifest_path)
        assert loaded == manifest


def test_cli_missing_user_agent_exit_1(monkeypatch, capsys):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    exit_code = cli_main(["--user-agent", ""])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "SEC_USER_AGENT environment variable is required by SEC EDGAR fair access policy" in captured.err


def test_cli_download_filings_success(tmp_path: Path, monkeypatch):
    # Patch EdgarClient to use mock transport inside CLI
    orig_init = EdgarClient.__init__

    def mock_init(self, *args, **kwargs):
        kwargs["client"] = httpx.Client(transport=make_mock_transport())
        kwargs["min_interval"] = 0.01
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(EdgarClient, "__init__", mock_init)

    exit_code = cli_main([
        "--tickers", "NVDA",
        "--years", "1",
        "--output-dir", str(tmp_path),
        "--user-agent", "DocPilot research test@example.com",
    ])
    assert exit_code == 0
    assert (tmp_path / "NVDA_2024_10K.htm").exists()
    assert (tmp_path / "manifest.json").exists()
