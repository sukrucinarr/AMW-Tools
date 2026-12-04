#!/usr/bin/env python3
"""DocPilot CLI: Download SEC EDGAR 10-K Filings.

Usage:
    python scripts/download_filings.py --tickers NVDA AMD AAPL MSFT TSLA --years 1 --output-dir data/raw
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
import sys

# Ensure repository root is on sys.path for direct CLI execution
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from docpilot.config import settings
from docpilot.ingest.edgar import (
    DEFAULT_TARGET_TICKERS,
    EdgarClient,
    SecUserAgentMissingError,
    update_manifest,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("download_filings")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download SEC 10-K annual reports for DocPilot.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--tickers",
        nargs="+",
        default=DEFAULT_TARGET_TICKERS,
        help="List of stock tickers to download",
    )
    parser.add_argument(
        "--years",
        type=int,
        default=1,
        help="Number of recent 10-K filings per company to download",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=str(settings.RAW_DIR),
        help="Directory to store downloaded 10-K filings and manifest.json",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-download even if filing already exists locally",
    )
    parser.add_argument(
        "--user-agent",
        type=str,
        default=None,
        help="Optional SEC User-Agent string (overrides SEC_USER_AGENT env var)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"

    # Pre-validation for SEC_USER_AGENT
    if args.user_agent is not None:
        ua = args.user_agent
    else:
        ua = os.environ.get("SEC_USER_AGENT")
    if not ua or not ua.strip():
        sys.stderr.write(
            "Error: SEC_USER_AGENT environment variable is required by SEC EDGAR fair access policy. "
            "Please set it in .env (e.g., 'DocPilot research yourname@example.com').\n"
        )
        return 1

    print("=" * 60)
    print("DocPilot SEC EDGAR Ingestion Engine")
    print(f"Target Tickers: {', '.join(t.upper() for t in args.tickers)}")
    print(f"Filings per Ticker: {args.years}")
    print(f"Output Directory: {output_dir.resolve()}")
    print("=" * 60)

    downloaded_records = []
    failed_tickers = []

    try:
        with EdgarClient(user_agent=ua) as client:
            total = len(args.tickers)
            for idx, ticker in enumerate(args.tickers, 1):
                ticker = ticker.upper()
                print(f"\n[{idx}/{total}] Fetching filings for {ticker}...")
                try:
                    filings = client.get_recent_10k_metadata(ticker=ticker, years=args.years)
                    if not filings:
                        print(f"  [!] No 10-K filings found for {ticker}")
                        failed_tickers.append(ticker)
                        continue

                    for f_info in filings:
                        record = client.download_filing(f_info, output_dir=output_dir, force=args.force)
                        size_kb = Path(record.file_path).stat().st_size / 1024
                        print(f"  [✓] Downloaded {ticker} FY{record.fiscal_year} -> {record.file_path} ({size_kb:.1f} KB)")
                        downloaded_records.append(record)

                except Exception as exc:
                    logger.error("Failed processing %s: %s", ticker, exc)
                    failed_tickers.append(ticker)

        # Update manifest
        if downloaded_records:
            manifest = update_manifest(manifest_path, downloaded_records)
            print("\n" + "=" * 60)
            print(f"[✓] Successfully cataloged {len(manifest)} total filings in {manifest_path}")
            print("=" * 60)

        if failed_tickers:
            print(f"\n[!] Completed with warnings: failed tickers: {', '.join(failed_tickers)}")
            return 1 if not downloaded_records else 0

        return 0

    except SecUserAgentMissingError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    except Exception as exc:
        logger.exception("Fatal error during filing download: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
