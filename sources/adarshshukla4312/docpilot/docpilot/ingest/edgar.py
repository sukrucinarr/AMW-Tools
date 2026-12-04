"""SEC EDGAR 10-K filings ingestion engine for DocPilot.

Handles ticker-to-CIK resolution, submission queries, raw filing HTML downloads,
rate limiting (<= 10 req/s), exponential backoff retry, and manifest management.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

SEC_TICKERS_URL: str = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL: str = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_ARCHIVE_URL: str = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{primary_doc}"

DEFAULT_TARGET_TICKERS: list[str] = ["NVDA", "AMD", "AAPL", "MSFT", "TSLA"]


class EdgarError(Exception):
    """Base exception for SEC EDGAR operations."""


class SecUserAgentMissingError(ValueError, EdgarError):
    """Raised when SEC_USER_AGENT environment variable or parameter is missing/empty."""


class EdgarDownloadError(EdgarError):
    """Raised when a filing document cannot be retrieved after retries."""


@dataclass
class FilingMetadata:
    """Catalog metadata record for a downloaded 10-K filing."""

    ticker: str
    company_name: str
    cik: int
    fiscal_year: int
    filing_date: str
    report_date: str
    accession_number: str
    primary_document: str
    source_url: str
    file_path: str
    download_timestamp: str

    def to_dict(self) -> dict[str, Any]:
        """Convert metadata to dictionary representation."""
        return asdict(self)


class RateLimiter:
    """Thread-safe rate limiter enforcing minimum spacing between HTTP requests."""

    def __init__(self, requests_per_second: float = 10.0, min_interval: float = 0.15) -> None:
        self.min_interval: float = max(1.0 / requests_per_second, min_interval)
        self.last_request_time: float = 0.0
        self._lock: threading.Lock = threading.Lock()

    def acquire(self) -> None:
        """Wait if needed to ensure at least min_interval seconds between calls."""
        with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_request_time
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            self.last_request_time = time.monotonic()


class EdgarClient:
    """High-level client for querying SEC EDGAR and downloading 10-K filings."""

    def __init__(
        self,
        user_agent: str | None = None,
        rate_limit: float = 10.0,
        min_interval: float = 0.15,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        # Resolve SEC_USER_AGENT from parameter, config, or environment
        if user_agent is None:
            user_agent = os.getenv("SEC_USER_AGENT")

        if not user_agent or not user_agent.strip():
            raise SecUserAgentMissingError(
                "Error: SEC_USER_AGENT environment variable is required by SEC EDGAR fair access policy. "
                "Please set it in .env (e.g., 'DocPilot research yourname@example.com')."
            )

        ua_clean = user_agent.strip()
        self.user_agent: str = ua_clean
        self.rate_limiter: RateLimiter = RateLimiter(requests_per_second=rate_limit, min_interval=min_interval)
        self.headers: dict[str, str] = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip, deflate",
        }
        self._client: httpx.Client = client or httpx.Client(timeout=timeout)
        self._owns_client: bool = client is None
        self._ticker_cache: dict[str, tuple[int, str]] = {}

    def close(self) -> None:
        """Close underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> EdgarClient:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _get_with_retry(self, url: str, max_retries: int = 3) -> httpx.Response:
        """Executes GET request with rate-limiting, exponential backoff, and 429/5xx retry."""
        last_response: httpx.Response | None = None
        for attempt in range(max_retries + 1):
            self.rate_limiter.acquire()
            try:
                response = self._client.get(url, headers=self.headers)
                last_response = response
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < max_retries:
                        retry_after = response.headers.get("Retry-After")
                        if retry_after and retry_after.isdigit():
                            wait = max(float(retry_after), 1.0)
                        else:
                            wait = float(2 ** attempt)  # 1s, 2s, 4s
                        logger.warning(
                            "HTTP %d from %s (attempt %d/%d). Backing off for %.1fs...",
                            response.status_code,
                            url,
                            attempt + 1,
                            max_retries,
                            wait,
                        )
                        time.sleep(wait)
                        continue
                    else:
                        raise EdgarDownloadError(
                            f"HTTP {response.status_code} from {url} after {max_retries} retries"
                        )
                response.raise_for_status()
                return response
            except httpx.RequestError as exc:
                if attempt < max_retries:
                    wait = float(2 ** attempt)
                    logger.warning(
                        "Network error querying %s: %s (attempt %d/%d). Retrying in %.1fs...",
                        url,
                        exc,
                        attempt + 1,
                        max_retries,
                        wait,
                    )
                    time.sleep(wait)
                else:
                    raise EdgarDownloadError(f"Failed to connect to {url} after {max_retries} retries: {exc}") from exc

        if last_response is not None:
            last_response.raise_for_status()
            return last_response
        raise EdgarDownloadError(f"Failed to retrieve {url}")

    def resolve_ticker(self, ticker: str) -> tuple[int, str]:
        """Resolves stock ticker symbol to (CIK integer, Company Title)."""
        ticker_norm = ticker.upper().strip()
        if not self._ticker_cache:
            response = self._get_with_retry(SEC_TICKERS_URL)
            data = response.json()
            for item in data.values():
                t = item.get("ticker", "").upper().strip()
                c = int(item["cik_str"])
                title = item.get("title", "")
                if t:
                    self._ticker_cache[t] = (c, title)

        if ticker_norm not in self._ticker_cache:
            raise ValueError(f"Ticker '{ticker}' not found in SEC company directory.")
        return self._ticker_cache[ticker_norm]

    def get_recent_10k_metadata(self, ticker: str, years: int = 1) -> list[dict[str, Any]]:
        """Queries company submissions and extracts the latest N 10-K filing records."""
        cik, company_title = self.resolve_ticker(ticker)
        url = SEC_SUBMISSIONS_URL.format(cik=cik)
        response = self._get_with_retry(url)
        data = response.json()

        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        filing_dates = recent.get("filingDate", [])
        report_dates = recent.get("reportDate", [])
        primary_docs = recent.get("primaryDocument", [])

        results: list[dict[str, Any]] = []
        for i, form in enumerate(forms):
            if form == "10-K":
                report_date = report_dates[i] if i < len(report_dates) else ""
                filing_date = filing_dates[i] if i < len(filing_dates) else ""
                fy = derive_fiscal_year(report_date, filing_date)
                results.append({
                    "ticker": ticker.upper(),
                    "company_name": company_title,
                    "cik": cik,
                    "fiscal_year": fy,
                    "filing_date": filing_date,
                    "report_date": report_date,
                    "accession_number": accessions[i],
                    "primary_document": primary_docs[i],
                })
                if len(results) >= years:
                    break

        if not results:
            logger.warning("No 10-K filings found for %s (CIK %010d)", ticker, cik)
        return results

    def download_filing(
        self,
        filing_info: dict[str, Any],
        output_dir: Path | str,
        force: bool = False,
    ) -> FilingMetadata:
        """Downloads filing document HTML and saves to {output_dir}/{TICKER}_{fy}_10K.htm."""
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        ticker = filing_info["ticker"].upper()
        fy = filing_info["fiscal_year"]
        cik = filing_info["cik"]
        accession = filing_info["accession_number"]
        primary_doc = filing_info["primary_document"]

        filename = f"{ticker}_{fy}_10K.htm"
        file_dest = out_path / filename

        accession_clean = accession.replace("-", "")
        source_url = SEC_ARCHIVE_URL.format(cik=int(cik), accession_nodash=accession_clean, primary_doc=primary_doc)

        if not force and file_dest.exists() and file_dest.stat().st_size > 1000:
            logger.info("File already exists, skipping download: %s", file_dest)
        else:
            logger.info("Downloading %s FY%d 10-K from %s...", ticker, fy, source_url)
            response = self._get_with_retry(source_url)
            file_dest.write_bytes(response.content)

        return FilingMetadata(
            ticker=ticker,
            company_name=filing_info["company_name"],
            cik=cik,
            fiscal_year=fy,
            filing_date=filing_info["filing_date"],
            report_date=filing_info["report_date"],
            accession_number=accession,
            primary_document=primary_doc,
            source_url=source_url,
            file_path=str(file_dest.as_posix()),
            download_timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )


def derive_fiscal_year(report_date: str, filing_date: str = "") -> int:
    """Derives integer fiscal year from reportDate ISO string (or filingDate fallback)."""
    if report_date and "-" in report_date:
        return int(report_date.split("-")[0])
    if filing_date and "-" in filing_date:
        return int(filing_date.split("-")[0])
    raise ValueError(f"Unable to derive fiscal year from report_date='{report_date}', filing_date='{filing_date}'")


def load_manifest(manifest_path: Path | str) -> list[dict[str, Any]]:
    """Loads manifest.json or returns empty list if not present."""
    p = Path(manifest_path)
    if not p.exists():
        return []
    try:
        content = p.read_text(encoding="utf-8")
        return json.loads(content) if content.strip() else []
    except Exception as exc:
        logger.warning("Could not read existing manifest at %s: %s", p, exc)
        return []


def update_manifest(manifest_path: Path | str, new_records: list[FilingMetadata]) -> list[dict[str, Any]]:
    """Merges new records into manifest.json, deduplicating on (ticker, fiscal_year)."""
    p = Path(manifest_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    existing = load_manifest(p)
    records_by_key: dict[tuple[str, int], dict[str, Any]] = {
        (rec["ticker"].upper(), int(rec["fiscal_year"])): rec for rec in existing
    }

    for record in new_records:
        rec_dict = record.to_dict()
        key = (record.ticker.upper(), record.fiscal_year)
        records_by_key[key] = rec_dict

    merged = sorted(records_by_key.values(), key=lambda r: (r["ticker"], -r["fiscal_year"]))
    p.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged
