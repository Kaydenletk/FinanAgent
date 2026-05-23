"""10-K parser — HTML → cleaned text chunks with page/section metadata.

Strategy:
- bs4 strips boilerplate (script, style, table of contents).
- We slice text into "section windows" by matching standard 10-K headers
  (Item 1, Item 1A Risk Factors, Item 7 MD&A, Item 8 Financials, etc.).
- Within each section we produce sentence-window chunks (~600 tokens worth).
- Page numbers come from `<hr>` tags or `Page N` markers when present;
  otherwise we approximate with a running counter.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup

from finagent.logging_setup import get_logger

log = get_logger(__name__)

# Canonical 10-K section anchors
SECTION_PATTERNS = [
    ("BUSINESS", r"item\s+1\b(?!\d)\.?\s*business"),
    ("RISK_FACTORS", r"item\s+1a\.?\s*risk\s+factors"),
    ("UNRESOLVED_STAFF_COMMENTS", r"item\s+1b\.?\s*unresolved"),
    ("PROPERTIES", r"item\s+2\.?\s*properties"),
    ("LEGAL_PROCEEDINGS", r"item\s+3\.?\s*legal\s+proceedings"),
    ("MARKET_FOR_REGISTRANT", r"item\s+5\.?\s*market\s+for"),
    ("SELECTED_FINANCIAL", r"item\s+6\.?\s*selected"),
    ("MD_AND_A", r"item\s+7\.?\s*management.?s\s+discussion"),
    ("QUANT_QUAL_MARKET_RISK", r"item\s+7a\.?\s*quantitative"),
    ("FINANCIAL_STATEMENTS", r"item\s+8\.?\s*financial\s+statements"),
    ("CHANGES_IN_ACCOUNTING", r"item\s+9\.?\s*changes"),
    ("CONTROLS_AND_PROCEDURES", r"item\s+9a\.?\s*controls"),
    ("DIRECTORS_AND_OFFICERS", r"item\s+10\.?\s*directors"),
    ("EXECUTIVE_COMPENSATION", r"item\s+11\.?\s*executive\s+compensation"),
    ("SECURITY_OWNERSHIP", r"item\s+12\.?\s*security\s+ownership"),
    ("RELATED_TRANSACTIONS", r"item\s+13\.?\s*certain\s+relationships"),
    ("ACCOUNTANT_FEES", r"item\s+14\.?\s*principal\s+accountant"),
]

CHUNK_CHARS = 2400          # ~600 tokens
CHUNK_OVERLAP = 300


@dataclass
class Chunk:
    chunk_id: str
    filing_id: str
    ticker: str
    page: int
    section: str
    text: str
    char_start: int = 0
    char_end: int = 0
    meta: dict = field(default_factory=dict)


def parse_10k_html(
    html_path: Path,
    *,
    filing_id: str,
    ticker: str,
) -> list[Chunk]:
    raw = html_path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(raw, "lxml")

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    # Page markers in EDGAR HTML are inconsistent. Use <hr> as cheap page break.
    text_parts: list[str] = []
    page = 1
    page_map: list[tuple[int, int]] = []  # (char_index, page_number)
    char_idx = 0
    for node in soup.body.descendants if soup.body else soup.descendants:
        if getattr(node, "name", None) == "hr":
            page += 1
            page_map.append((char_idx, page))
            continue
        if hasattr(node, "string") and node.string:
            s = re.sub(r"[ \t\xa0]+", " ", node.string).strip()
            if s:
                text_parts.append(s)
                char_idx += len(s) + 1
    full = "\n".join(text_parts)
    if not page_map:
        page_map = [(0, 1)]

    sections = _split_into_sections(full)
    log.info(
        "Parsed %s: %d chars, %d sections, ~%d pages",
        html_path.name, len(full), len(sections), page,
    )

    chunks: list[Chunk] = []
    for section_name, section_text, section_start in sections:
        chunks.extend(
            _window_chunks(
                section_text,
                section_name=section_name,
                section_start_abs=section_start,
                page_map=page_map,
                filing_id=filing_id,
                ticker=ticker,
            )
        )
    return chunks


def _split_into_sections(text: str) -> list[tuple[str, str, int]]:
    """Find section header positions, slice text between them."""
    lowered = text.lower()
    hits: list[tuple[int, str]] = []
    for name, pat in SECTION_PATTERNS:
        for m in re.finditer(pat, lowered):
            hits.append((m.start(), name))
    hits.sort()
    if not hits:
        return [("BODY", text, 0)]

    out: list[tuple[str, str, int]] = []
    for i, (start, name) in enumerate(hits):
        end = hits[i + 1][0] if i + 1 < len(hits) else len(text)
        out.append((name, text[start:end], start))
    return out


def _window_chunks(
    section_text: str,
    *,
    section_name: str,
    section_start_abs: int,
    page_map: list[tuple[int, int]],
    filing_id: str,
    ticker: str,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    n = len(section_text)
    if n == 0:
        return chunks
    start = 0
    while start < n:
        end = min(start + CHUNK_CHARS, n)
        # nudge to nearest sentence boundary backwards
        if end < n:
            dot = section_text.rfind(". ", start + CHUNK_CHARS // 2, end)
            if dot != -1:
                end = dot + 1
        text = section_text[start:end].strip()
        if len(text) < 200:
            start = end
            continue
        abs_start = section_start_abs + start
        page = _page_for_offset(abs_start, page_map)
        chunk_id = _hash_id(filing_id, section_name, abs_start, text)
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                filing_id=filing_id,
                ticker=ticker,
                page=page,
                section=section_name,
                text=text,
                char_start=abs_start,
                char_end=section_start_abs + end,
            )
        )
        start = end - CHUNK_OVERLAP if end < n else n
    return chunks


def _page_for_offset(offset: int, page_map: list[tuple[int, int]]) -> int:
    page = page_map[0][1]
    for off, p in page_map:
        if off <= offset:
            page = p
        else:
            break
    return page


def _hash_id(filing_id: str, section: str, start: int, text: str) -> str:
    h = hashlib.sha256(f"{filing_id}:{section}:{start}:{text[:64]}".encode()).hexdigest()
    return f"{filing_id}::{section}::{h[:12]}"
