"""Section-aware recursive chunker for DocPilot.

Splits document sections recursively across paragraph breaks, line breaks,
sentence boundaries, spaces, and characters while strictly preserving section boundaries
and generating embedding context headers.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional

from docpilot.ingest.parse import Section

SENTENCE_SPLIT_REGEX = re.compile(r"(?<=[.?!])\s+")


@dataclass
class Chunk:
    """Represents a discrete text chunk indexed for hybrid retrieval.

    Attributes:
        chunk_id: Stable identifier formatted as f"{ticker}-{fy}-{item}-{n:04d}".
        text: Raw chunk body text with pipe-delimited tables preserved.
        ticker: Uppercase ticker symbol (e.g., 'NVDA').
        company: Clean company name (e.g., 'NVIDIA CORP').
        fiscal_year: Four-digit fiscal year (e.g., 2024).
        item: 10-K item identifier (e.g., '1', '1A', '7', '8').
        section_title: Title of parent section (e.g., "Management's Discussion and Analysis").
        source_url: Canonical SEC EDGAR URL or local file path.
        page: Optional PDF page number (None for HTML filings).
    """

    chunk_id: str
    text: str
    ticker: str
    company: str
    fiscal_year: int
    item: str
    section_title: str
    source_url: str
    page: Optional[int] = None


def _split_by_separator(text: str, separator: str) -> list[str]:
    """Splits text by a given separator string or token."""
    if not text:
        return []
    if separator == "SENTENCE":
        splits = SENTENCE_SPLIT_REGEX.split(text)
        return [s for s in splits if s]
    elif separator == "":
        return list(text)
    else:
        splits = text.split(separator)
        return [s for s in splits if s]


def _merge_splits(
    splits: list[str],
    separator: str,
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """Merges split fragments into chunks respecting chunk_size and overlap."""
    join_sep = "" if separator == "" else (" " if separator == "SENTENCE" else separator)
    chunks: list[str] = []
    current_doc: list[str] = []
    current_length = 0

    for split in splits:
        split_len = len(split)
        # Length if added
        add_len = split_len + (len(join_sep) if current_doc else 0)

        if current_length + add_len > chunk_size and current_doc:
            doc_text = join_sep.join(current_doc).strip()
            if doc_text:
                chunks.append(doc_text)

            # Build overlap buffer from the tail of current_doc
            overlap_doc: list[str] = []
            overlap_length = 0
            for item in reversed(current_doc):
                item_len = len(item) + (len(join_sep) if overlap_doc else 0)
                if overlap_length + item_len <= overlap:
                    overlap_doc.insert(0, item)
                    overlap_length += item_len
                else:
                    break

            current_doc = list(overlap_doc)
            current_length = sum(len(x) for x in current_doc) + max(0, len(current_doc) - 1) * len(join_sep)

        current_doc.append(split)
        current_length += split_len + (len(join_sep) if len(current_doc) > 1 else 0)

    if current_doc:
        doc_text = join_sep.join(current_doc).strip()
        if doc_text:
            chunks.append(doc_text)

    return chunks


def _split_recursive(
    text: str,
    separators: list[str],
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """Internal recursive text splitting function."""
    if not text.strip():
        return []

    if len(text) <= chunk_size:
        return [text.strip()]

    # Choose the first separator that appears in text
    chosen_sep = None
    chosen_idx = 0
    for idx, sep in enumerate(separators):
        if sep == "SENTENCE":
            if SENTENCE_SPLIT_REGEX.search(text):
                chosen_sep = sep
                chosen_idx = idx
                break
        elif sep == "":
            chosen_sep = sep
            chosen_idx = idx
            break
        elif sep in text:
            chosen_sep = sep
            chosen_idx = idx
            break

    if chosen_sep is None:
        chosen_sep = ""
        chosen_idx = len(separators) - 1

    raw_splits = _split_by_separator(text, chosen_sep)
    final_chunks: list[str] = []
    good_splits: list[str] = []

    for piece in raw_splits:
        if len(piece) <= chunk_size:
            good_splits.append(piece)
        else:
            # First merge any accumulated good_splits
            if good_splits:
                merged = _merge_splits(good_splits, chosen_sep, chunk_size, overlap)
                final_chunks.extend(merged)
                good_splits = []

            # Recursively split oversized piece using finer separators
            finer_separators = separators[chosen_idx + 1:] if chosen_idx + 1 < len(separators) else [""]
            sub_chunks = _split_recursive(piece, finer_separators, chunk_size, overlap)
            final_chunks.extend(sub_chunks)

    if good_splits:
        merged = _merge_splits(good_splits, chosen_sep, chunk_size, overlap)
        final_chunks.extend(merged)

    return [c for c in final_chunks if c.strip()]


def recursive_split_text(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[str]:
    """Recursively splits text into chunks of at most chunk_size characters with overlap.

    Hierarchy: \\n\\n -> \\n -> sentence boundaries -> spaces -> characters.

    Args:
        text: Input string.
        chunk_size: Maximum character count per chunk.
        overlap: Character count overlap between consecutive chunks.

    Returns:
        List of chunk strings.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    if overlap < 0:
        raise ValueError(f"overlap must be non-negative, got {overlap}")
    if overlap >= chunk_size:
        raise ValueError(f"overlap ({overlap}) must be strictly less than chunk_size ({chunk_size})")

    clean_text = text.strip()
    if not clean_text:
        return []

    separators = ["\n\n", "\n", "SENTENCE", " ", ""]
    return _split_recursive(clean_text, separators, chunk_size, overlap)


def get_short_section_title(item: str, full_title: str) -> str:
    """Provides a concise, high-signal section label for embedding prefixes."""
    mapping = {
        "1": "Business",
        "1A": "Risk Factors",
        "1B": "Unresolved Comments",
        "1C": "Cybersecurity",
        "2": "Properties",
        "3": "Legal Proceedings",
        "4": "Mine Safety",
        "5": "Market Equity",
        "6": "Reserved",
        "7": "MD&A",
        "7A": "Market Risk",
        "8": "Financial Statements",
        "9": "Accountant Changes",
        "9A": "Controls & Procedures",
        "9B": "Other Information",
        "9C": "Foreign Disclosures",
        "10": "Governance",
        "11": "Compensation",
        "12": "Ownership",
        "13": "Transactions",
        "14": "Accountant Fees",
        "15": "Exhibits",
        "16": "Summary",
    }
    item_norm = item.upper()
    if item_norm in mapping:
        return mapping[item_norm]
    clean_title = full_title.strip()
    if clean_title:
        return clean_title[:20].strip()
    return f"Item {item}"


def format_context_header(chunk: Chunk) -> str:
    """Formats the context header: [COMPANY FY... 10-K | Item ... Title] """
    short_title = get_short_section_title(chunk.item, chunk.section_title)
    return f"[{chunk.company} FY{chunk.fiscal_year} 10-K | Item {chunk.item} {short_title}] "


def get_embedding_text(chunk: Chunk) -> str:
    """Returns the text passed to SentenceTransformer.encode().

    Combines the context header prefix with chunk.text.
    NOTE: The context header is NEVER prepended to chunk.text in storage or display.
    """
    return format_context_header(chunk) + chunk.text


MIN_CHUNK_CHARS = 80


def merge_tiny_chunks(
    chunks: list[str], max_chars: int, min_chars: int = MIN_CHUNK_CHARS
) -> list[str]:
    """Folds heading-only fragments (e.g. "Income Taxes") into the chunk that follows them.

    The recursive splitter breaks on blank lines, so a sub-heading can end up alone in a chunk.
    Alone it is useless to retrieval (and BM25's length normalization over-rewards very short
    documents); attached to the next chunk it labels that chunk's content. A section that is tiny
    in total (Item 1B: "None.") is kept as is: it is a genuine answer.
    """
    merged: list[str] = []
    carry = ""
    for chunk in chunks:
        if carry and len(carry) + 1 + len(chunk) > max_chars:
            merged.append(carry)  # can't fold without breaking the size limit: keep it separate
            carry = ""
        text = f"{carry}\n{chunk}" if carry else chunk
        if len(text) < min_chars:
            carry = text
            continue
        merged.append(text)
        carry = ""
    if carry:
        if merged and carry in merged[-1]:
            pass  # a trailing fragment is usually leftover overlap the previous chunk already holds
        elif merged and len(merged[-1]) + 1 + len(carry) <= max_chars:
            merged[-1] = f"{merged[-1]}\n{carry}"
        else:
            merged.append(carry)
    return merged


def chunk_sections(
    sections: list[Section],
    company: str,
    source_url: str,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[Chunk]:
    """Chunks a list of sections, strictly isolating each section.

    Guarantees:
    1. Chunks from Section A never contain text or overlap from Section B.
    2. Chunk IDs are formatted as f"{ticker}-{fy}-{item}-{n:04d}" resetting n per item.
    """
    all_chunks: list[Chunk] = []
    # Numbering is per (ticker, year, item) across ALL sections: a filing can contain several
    # sections with the same item number, and restarting at 0001 for each would create
    # duplicate chunk IDs (which corrupts citations and the index's id → chunk lookup).
    item_counters: dict[tuple[str, int, str], int] = {}

    for section in sections:
        # Each section is chunked in total isolation
        raw_chunks = merge_tiny_chunks(
            recursive_split_text(section.text, chunk_size=chunk_size, overlap=overlap),
            max_chars=chunk_size,
        )

        for chunk_text in raw_chunks:
            key = (section.ticker, section.fiscal_year, section.item)
            item_counters[key] = item_counters.get(key, 0) + 1
            chunk_id = f"{section.ticker}-{section.fiscal_year}-{section.item}-{item_counters[key]:04d}"

            chunk = Chunk(
                chunk_id=chunk_id,
                text=chunk_text,
                ticker=section.ticker,
                company=company,
                fiscal_year=section.fiscal_year,
                item=section.item,
                section_title=section.title,
                source_url=source_url,
                page=section.page,
            )
            all_chunks.append(chunk)

    return all_chunks
