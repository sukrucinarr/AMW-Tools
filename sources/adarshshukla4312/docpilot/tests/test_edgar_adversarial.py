"""Adversarial stress-test and empirical verification suite for SEC EDGAR Ingestion Engine.

Tested areas:
1. RateLimiter bursts, spacing (>= 0.12s, <= 10 req/s), multi-threaded pacing.
2. Retry & exponential backoff under HTTP 429, 500, 502, 503, 504, Retry-After header, exhaustion.
3. SEC_USER_AGENT validation matrix (empty, whitespace, missing) and CLI exit code / error message.
4. CIK resolution with 10-digit zero padding, case insensitivity, unknown tickers.
5. Fiscal year derivation across edge cases (NVDA Jan, AAPL Sep, MSFT Jun, TSLA Dec, fallback).
6. Manifest updating, deduplication on (ticker, fiscal_year), sorting, valid JSON formatting.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from docpilot.ingest.edgar import (
    DEFAULT_TARGET_TICKERS,
    EdgarClient,
    EdgarDownloadError,
    FilingMetadata,
    RateLimiter,
    SEC_ARCHIVE_URL,
    SEC_SUBMISSIONS_URL,
    SEC_TICKERS_URL,
    SecUserAgentMissingError,
    derive_fiscal_year,
    load_manifest,
    update_manifest,
)
from scripts.download_filings import main as cli_main

MOCK_TICKERS_DATA = {
    "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
    "1": {"cik_str": 2488, "ticker": "AMD", "title": "ADVANCED MICRO DEVICES INC"},
    "2": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "3": {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"},
    "4": {"cik_str": 1318605, "ticker": "TSLA", "title": "TESLA, INC."},
}

MOCK_HTML_CONTENT = b"<html><body>Item 7. Financial Summary.</body></html>"


def make_mock_transport(
    status_code: int = 200,
    retry_after: str | None = None,
    fail_count: int = 0,
    recorded_urls: list[str] | None = None,
):
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if recorded_urls is not None:
            recorded_urls.append(url_str)

        if "company_tickers.json" in url_str:
            return httpx.Response(200, json=MOCK_TICKERS_DATA)
        elif "submissions/CIK" in url_str:
            return httpx.Response(200, json={
                "cik": "0001045810",
                "name": "NVIDIA CORP",
                "filings": {
                    "recent": {
                        "accessionNumber": ["0001045810-24-000029"],
                        "filingDate": ["2024-02-21"],
                        "reportDate": ["2024-01-28"],
                        "form": ["10-K"],
                        "primaryDocument": ["nvda-20240128.htm"],
                    }
                },
            })
        elif "Archives/edgar/data" in url_str:
            attempts["count"] += 1
            if attempts["count"] <= fail_count:
                headers = {}
                if retry_after is not None:
                    headers["Retry-After"] = str(retry_after)
                return httpx.Response(status_code, headers=headers)
            return httpx.Response(200, content=MOCK_HTML_CONTENT)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


# ==============================================================================
# 1. RateLimiter Empirical Stress Tests
# ==============================================================================

def test_rate_limiter_burst_spacing():
    """Asserts that sequential bursts of requests are throttled to <= 10 req/s with >= 0.12s spacing."""
    # RateLimiter defaults: requests_per_second=10.0, min_interval=0.15
    limiter = RateLimiter(requests_per_second=10.0, min_interval=0.15)
    
    timestamps: list[float] = []
    # Execute a burst of 10 rapid acquires
    for _ in range(10):
        limiter.acquire()
        timestamps.append(time.monotonic())

    # Measure spacing between consecutive acquisitions
    spacings = [timestamps[i] - timestamps[i - 1] for i in range(1, len(timestamps))]
    
    # 1. Each inter-request spacing must be at least 0.12s (allowing timer jitter against 0.15s nominal)
    for idx, s in enumerate(spacings):
        assert s >= 0.12, f"Spacing between request {idx} and {idx+1} was {s:.4f}s, expected >= 0.12s"

    # 2. Overall throughput across 10 requests must be <= 10 req/s
    total_duration = timestamps[-1] - timestamps[0]
    rate = (len(timestamps) - 1) / total_duration
    assert rate <= 10.0, f"Request rate was {rate:.2f} req/s, expected <= 10.0 req/s"
    assert total_duration >= 9 * 0.12, f"Total duration was {total_duration:.3f}s, expected >= {9 * 0.12:.3f}s"


def test_rate_limiter_multithreaded_burst():
    """Asserts that concurrent threads bursting acquire() maintain thread safety and spacing >= 0.12s."""
    limiter = RateLimiter(requests_per_second=10.0, min_interval=0.15)
    completion_times: list[float] = []
    lock = concurrent.futures.thread.threading.Lock()

    def worker():
        limiter.acquire()
        t = time.monotonic()
        with lock:
            completion_times.append(t)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(worker) for _ in range(8)]
        concurrent.futures.wait(futures)

    assert len(completion_times) == 8
    completion_times.sort()
    spacings = [completion_times[i] - completion_times[i - 1] for i in range(1, len(completion_times))]

    for idx, s in enumerate(spacings):
        assert s >= 0.12, f"Concurrent spacing between {idx} and {idx+1} was {s:.4f}s, expected >= 0.12s"


# ==============================================================================
# 2. Retry & Exponential Backoff Empirical Tests (HTTP 429 & 5xx)
# ==============================================================================

@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
def test_retry_exhaustion_exponential_backoff(status_code: int):
    """Asserts exponential backoff sequence (1s, 2s, 4s) and eventual EdgarDownloadError on repeated failure."""
    virtual_time = 1000.0
    sleeps: list[float] = []

    def fake_time():
        return virtual_time

    def fake_sleep(seconds: float):
        nonlocal virtual_time
        sleeps.append(seconds)
        virtual_time += seconds

    transport = make_mock_transport(status_code=status_code, fail_count=10)
    client = httpx.Client(transport=transport)

    with patch("time.monotonic", side_effect=fake_time), patch("time.sleep", side_effect=fake_sleep):
        with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
            with pytest.raises(EdgarDownloadError) as exc_info:
                edgar._get_with_retry("https://www.sec.gov/Archives/edgar/data/1045810/test.htm", max_retries=3)

            assert f"HTTP {status_code}" in str(exc_info.value)
            assert "after 3 retries" in str(exc_info.value)

    # Verify backoff sequence was exactly 2^0=1s, 2^1=2s, 2^2=4s
    assert sleeps == [1.0, 2.0, 4.0], f"Expected exponential backoff [1.0, 2.0, 4.0], got {sleeps}"


def test_retry_after_header_respected():
    """Asserts that 429 response with Retry-After header overrides default exponential backoff."""
    virtual_time = 1000.0
    sleeps: list[float] = []

    def fake_time():
        return virtual_time

    def fake_sleep(seconds: float):
        nonlocal virtual_time
        sleeps.append(seconds)
        virtual_time += seconds

    transport = make_mock_transport(status_code=429, retry_after="7", fail_count=2)
    client = httpx.Client(transport=transport)

    with patch("time.monotonic", side_effect=fake_time), patch("time.sleep", side_effect=fake_sleep):
        with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
            resp = edgar._get_with_retry("https://www.sec.gov/Archives/edgar/data/1045810/test.htm", max_retries=3)
            assert resp.status_code == 200

    # Two failures with Retry-After: 7, then success
    assert sleeps == [7.0, 7.0], f"Expected sleeps [7.0, 7.0], got {sleeps}"


def test_transient_503_recovers_on_third_attempt():
    """Asserts recovery after 2 failed attempts on HTTP 503 Service Unavailable."""
    virtual_time = 1000.0
    sleeps: list[float] = []

    def fake_time():
        return virtual_time

    def fake_sleep(seconds: float):
        nonlocal virtual_time
        sleeps.append(seconds)
        virtual_time += seconds

    transport = make_mock_transport(status_code=503, fail_count=2)
    client = httpx.Client(transport=transport)

    with patch("time.monotonic", side_effect=fake_time), patch("time.sleep", side_effect=fake_sleep):
        with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
            resp = edgar._get_with_retry("https://www.sec.gov/Archives/edgar/data/1045810/test.htm", max_retries=3)
            assert resp.status_code == 200
            assert resp.content == MOCK_HTML_CONTENT

    assert sleeps == [1.0, 2.0]


def test_client_error_404_fails_immediately_without_retrying():
    """Asserts that 404 Not Found does not enter retry loop and raises immediately."""
    sleeps: list[float] = []
    transport = httpx.MockTransport(lambda req: httpx.Response(404))
    client = httpx.Client(transport=transport)

    with patch("time.sleep", side_effect=lambda s: sleeps.append(s)):
        with EdgarClient(user_agent="DocPilot research test@example.com", client=client, min_interval=0.001) as edgar:
            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                edgar._get_with_retry("https://www.sec.gov/Archives/edgar/data/1045810/missing.htm")
            assert exc_info.value.response.status_code == 404

    assert len(sleeps) == 0, "404 should not trigger retry sleep"


# ==============================================================================
# 3. SEC_USER_AGENT Validation & CLI Exit Code Tests
# ==============================================================================

MANDATED_UA_ERROR = (
    "Error: SEC_USER_AGENT environment variable is required by SEC EDGAR fair access policy. "
    "Please set it in .env (e.g., 'DocPilot research yourname@example.com')."
)


@pytest.mark.parametrize("invalid_ua", ["", "   ", "\t\r\n", " \n "])
def test_user_agent_invalid_string_raises(invalid_ua: str):
    """Asserts that empty or whitespace-only User-Agent raises SecUserAgentMissingError with mandated text."""
    with pytest.raises(SecUserAgentMissingError) as exc_info:
        EdgarClient(user_agent=invalid_ua)
    assert MANDATED_UA_ERROR in str(exc_info.value)


@pytest.mark.parametrize("env_val", ["", "   ", None])
def test_user_agent_missing_from_env_raises(monkeypatch, env_val: str | None):
    """Asserts that missing or blank SEC_USER_AGENT env var raises SecUserAgentMissingError."""
    if env_val is None:
        monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    else:
        monkeypatch.setenv("SEC_USER_AGENT", env_val)

    with pytest.raises(SecUserAgentMissingError) as exc_info:
        EdgarClient(user_agent=None)
    assert MANDATED_UA_ERROR in str(exc_info.value)


def test_cli_clean_exit_code_1_on_missing_or_whitespace_user_agent(monkeypatch, capsys):
    """Asserts CLI returns exit code 1 and writes exact mandated error to stderr."""
    # Test --user-agent ""
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    exit_code_1 = cli_main(["--user-agent", ""])
    assert exit_code_1 == 1
    err_1 = capsys.readouterr().err
    assert MANDATED_UA_ERROR in err_1

    # Test --user-agent "   "
    exit_code_2 = cli_main(["--user-agent", "   "])
    assert exit_code_2 == 1
    err_2 = capsys.readouterr().err
    assert MANDATED_UA_ERROR in err_2

    # Test no CLI flag and missing env var
    exit_code_3 = cli_main([])
    assert exit_code_3 == 1
    err_3 = capsys.readouterr().err
    assert MANDATED_UA_ERROR in err_3


def test_cli_subprocess_invocation_fails_with_exit_1():
    """Empirically invokes download_filings.py in an isolated child process without SEC_USER_AGENT."""
    repo_root = Path(__file__).resolve().parent.parent
    python_exe = sys.executable

    # Ensure SEC_USER_AGENT is not present in child env
    child_env = os.environ.copy()
    child_env.pop("SEC_USER_AGENT", None)

    cmd = [python_exe, "scripts/download_filings.py", "--user-agent", ""]
    result = subprocess.run(
        cmd,
        cwd=repo_root,
        env=child_env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, f"Expected returncode 1, got {result.returncode}"
    assert MANDATED_UA_ERROR in result.stderr


# ==============================================================================
# 4. CIK Resolution with 10-Digit Padding, Case Insensitivity & Unknown Tickers
# ==============================================================================

def test_cik_url_10_digit_zero_padding():
    """Empirically tests that CIK formatting adheres to 10-digit zero padding."""
    # AMD CIK is 2488 (4 digits) -> padded is 0000002488
    amd_url = SEC_SUBMISSIONS_URL.format(cik=2488)
    assert "submissions/CIK0000002488.json" in amd_url
    assert len("0000002488") == 10

    # AAPL CIK is 320193 (6 digits) -> padded is 0000320193
    aapl_url = SEC_SUBMISSIONS_URL.format(cik=320193)
    assert "submissions/CIK0000320193.json" in aapl_url
    assert len("0000320193") == 10

    # NVDA CIK is 1045810 (7 digits) -> padded is 0001045810
    nvda_url = SEC_SUBMISSIONS_URL.format(cik=1045810)
    assert "submissions/CIK0001045810.json" in nvda_url
    assert len("0001045810") == 10

    # Unpadded archive URL
    archive_url = SEC_ARCHIVE_URL.format(cik=1045810, accession_nodash="000104581024000029", primary_doc="nvda.htm")
    assert "/Archives/edgar/data/1045810/000104581024000029/nvda.htm" in archive_url


def test_cik_resolution_case_insensitivity_and_whitespace():
    """Asserts case insensitivity ('nvda', 'NVDA', 'NvDa') and whitespace tolerance in CIK lookup."""
    transport = make_mock_transport()
    client = httpx.Client(transport=transport)

    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        # NVDA variations
        for variant in ["NVDA", "nvda", "NvDa", "  nvda  ", "NVDA\t"]:
            cik, title = edgar.resolve_ticker(variant)
            assert cik == 1045810
            assert title == "NVIDIA CORP"

        # AMD variations
        for variant in ["AMD", "amd", "Amd"]:
            cik, title = edgar.resolve_ticker(variant)
            assert cik == 2488
            assert title == "ADVANCED MICRO DEVICES INC"

        # AAPL variations
        for variant in ["AAPL", "aapl"]:
            cik, title = edgar.resolve_ticker(variant)
            assert cik == 320193
            assert title == "Apple Inc."


def test_cik_resolution_unknown_ticker():
    """Asserts that unknown ticker raises ValueError with descriptive message."""
    transport = make_mock_transport()
    client = httpx.Client(transport=transport)

    with EdgarClient(user_agent="DocPilot research test@example.com", client=client) as edgar:
        with pytest.raises(ValueError, match="not found in SEC company directory"):
            edgar.resolve_ticker("NONEXISTENT_TICKER")


# ==============================================================================
# 5. Fiscal Year Derivation Across Edge Cases
# ==============================================================================

def test_fiscal_year_derivation_edge_cases():
    """Asserts fiscal year derivation across NVDA Jan fiscal end, AAPL Sep fiscal end, and fallback."""
    # NVDA January fiscal year end (FY2024 ended Jan 28, 2024)
    assert derive_fiscal_year("2024-01-28", "2024-02-21") == 2024
    # NVDA FY2023 ended Jan 29, 2023
    assert derive_fiscal_year("2023-01-29", "2023-02-24") == 2023

    # AAPL September fiscal year end (FY2024 ended Sep 28, 2024)
    assert derive_fiscal_year("2024-09-28", "2024-11-01") == 2024

    # MSFT June fiscal year end (FY2024 ended Jun 30, 2024)
    assert derive_fiscal_year("2024-06-30", "2024-07-30") == 2024

    # TSLA December fiscal year end (FY2023 ended Dec 31, 2023)
    assert derive_fiscal_year("2023-12-31", "2024-01-29") == 2023

    # Missing reportDate fallback to filingDate
    assert derive_fiscal_year("", "2024-02-21") == 2024
    assert derive_fiscal_year(None, "2024-02-21") == 2024

    # Both missing or malformed raises ValueError
    with pytest.raises(ValueError, match="Unable to derive fiscal year"):
        derive_fiscal_year("", "")

    with pytest.raises(ValueError, match="Unable to derive fiscal year"):
        derive_fiscal_year(None, None)

    with pytest.raises(ValueError, match="Unable to derive fiscal year"):
        derive_fiscal_year("invalid_date", "invalid_date")


# ==============================================================================
# 6. Atomic Manifest Updating & Deduplication Tests
# ==============================================================================

def test_manifest_deduplication_and_sorting(tmp_path: Path):
    """Empirically tests deduplication by (ticker, fiscal_year), descending FY sorting, and valid JSON."""
    manifest_path = tmp_path / "manifest.json"

    rec_nvda_2024_old = FilingMetadata(
        ticker="NVDA",
        company_name="NVIDIA CORP",
        cik=1045810,
        fiscal_year=2024,
        filing_date="2024-02-21",
        report_date="2024-01-28",
        accession_number="0001045810-24-000029",
        primary_document="nvda-20240128.htm",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128.htm",
        file_path="data/raw/NVDA_2024_10K.htm",
        download_timestamp="2026-11-10T10:00:00Z",
    )
    rec_amd_2024 = FilingMetadata(
        ticker="AMD",
        company_name="ADVANCED MICRO DEVICES INC",
        cik=2488,
        fiscal_year=2024,
        filing_date="2024-01-31",
        report_date="2023-12-30",
        accession_number="0000002488-24-000012",
        primary_document="amd-20231230.htm",
        source_url="https://www.sec.gov/Archives/edgar/data/2488/000000248824000012/amd-20231230.htm",
        file_path="data/raw/AMD_2024_10K.htm",
        download_timestamp="2026-11-11T12:00:00Z",
    )
    # 1. Initial write
    update_manifest(manifest_path, [rec_nvda_2024_old, rec_amd_2024])
    m1 = load_manifest(manifest_path)
    assert len(m1) == 2
    assert m1[0]["ticker"] == "AMD"  # Sorted alphabetically
    assert m1[1]["ticker"] == "NVDA"

    # 2. Update NVDA FY2024 with a new download timestamp and new primary doc (should overwrite, NOT duplicate)
    rec_nvda_2024_new = FilingMetadata(
        ticker="NVDA",
        company_name="NVIDIA CORP",
        cik=1045810,
        fiscal_year=2024,
        filing_date="2024-02-21",
        report_date="2024-01-28",
        accession_number="0001045810-24-000029",
        primary_document="nvda-20240128-revised.htm",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128-revised.htm",
        file_path="data/raw/NVDA_2024_10K.htm",
        download_timestamp="2026-11-11T15:00:00Z",
    )
    update_manifest(manifest_path, [rec_nvda_2024_new])
    m2 = load_manifest(manifest_path)
    assert len(m2) == 2, "Expected deduplication to keep total count at 2"
    nvda_rec = next(r for r in m2 if r["ticker"] == "NVDA")
    assert nvda_rec["download_timestamp"] == "2026-11-11T15:00:00Z"
    assert nvda_rec["primary_document"] == "nvda-20240128-revised.htm"

    # 3. Add NVDA FY2023 and NVDA FY2022 -> verify descending FY sort
    rec_nvda_2023 = FilingMetadata(
        ticker="NVDA", company_name="NVIDIA CORP", cik=1045810, fiscal_year=2023,
        filing_date="2023-02-24", report_date="2023-01-29",
        accession_number="0001045810-23-000017", primary_document="nvda-20230129.htm",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/000104581023000017/nvda-20230129.htm",
        file_path="data/raw/NVDA_2023_10K.htm", download_timestamp="2026-11-11T15:01:00Z",
    )
    rec_nvda_2022 = FilingMetadata(
        ticker="NVDA", company_name="NVIDIA CORP", cik=1045810, fiscal_year=2022,
        filing_date="2022-03-18", report_date="2022-01-30",
        accession_number="0001045810-22-000036", primary_document="nvda-20220130.htm",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/000104581022000036/nvda-20220130.htm",
        file_path="data/raw/NVDA_2022_10K.htm", download_timestamp="2026-11-11T15:02:00Z",
    )
    update_manifest(manifest_path, [rec_nvda_2023, rec_nvda_2022])
    m3 = load_manifest(manifest_path)
    assert len(m3) == 4

    tickers_and_fy = [(r["ticker"], r["fiscal_year"]) for r in m3]
    assert tickers_and_fy == [
        ("AMD", 2024),
        ("NVDA", 2024),
        ("NVDA", 2023),
        ("NVDA", 2022),
    ], f"Unexpected sorting order: {tickers_and_fy}"

    # 4. Direct JSON validity check
    raw_content = manifest_path.read_text(encoding="utf-8")
    parsed = json.loads(raw_content)
    assert isinstance(parsed, list)
    assert len(parsed) == 4


def test_manifest_deduplication_case_insensitivity(tmp_path: Path):
    """Asserts that ticker case variations ('nvda' vs 'NVDA') are deduplicated."""
    manifest_path = tmp_path / "manifest.json"

    rec1 = FilingMetadata(
        ticker="NVDA", company_name="NVIDIA CORP", cik=1045810, fiscal_year=2024,
        filing_date="2024-02-21", report_date="2024-01-28",
        accession_number="0001045810-24-000029", primary_document="nvda.htm",
        source_url="https://sec.gov", file_path="data/raw/NVDA_2024.htm", download_timestamp="2026-11-11T00:00:00Z",
    )
    rec2 = FilingMetadata(
        ticker="nvda", company_name="NVIDIA CORP", cik=1045810, fiscal_year=2024,
        filing_date="2024-02-21", report_date="2024-01-28",
        accession_number="0001045810-24-000029", primary_document="nvda.htm",
        source_url="https://sec.gov", file_path="data/raw/NVDA_2024.htm", download_timestamp="2026-11-11T01:00:00Z",
    )
    update_manifest(manifest_path, [rec1])
    update_manifest(manifest_path, [rec2])

    m = load_manifest(manifest_path)
    assert len(m) == 1
    assert m[0]["download_timestamp"] == "2026-11-11T01:00:00Z"
