"""Unit tests for 10-K parser — no network, no LLM."""
from __future__ import annotations

from pathlib import Path

import pytest

from finagent.ingestion.parser import parse_10k_html

SAMPLE_HTML = """
<html><body>
<p>UNITED STATES SECURITIES AND EXCHANGE COMMISSION</p>
<p>Form 10-K</p>
<hr/>
<p>Item 1. Business</p>
<p>Apple Inc. designs, manufactures, and markets smartphones, personal computers,
tablets, wearables, and accessories worldwide. The Company sells a variety of
related services through its retail stores, online stores, and direct sales force.
This section describes our principal products and the markets they serve in
substantial detail across multiple paragraphs that total more than two hundred
characters so that the chunker will keep them as a chunk during processing.</p>
<hr/>
<p>Item 1A. Risk Factors</p>
<p>Macroeconomic conditions, foreign exchange rates, and supply chain dependencies
on key Asia-based suppliers represent material risks to the Company's results of
operations. The Company depends on certain custom components manufactured by a
limited number of suppliers, and disruptions in supply or quality issues could
materially affect production. Again, we pad this section so the chunk threshold
of two hundred characters is comfortably exceeded for testing purposes.</p>
<hr/>
<p>Item 7. Management's Discussion and Analysis</p>
<p>Net sales for fiscal 2024 totaled three hundred eighty billion dollars,
representing a moderate increase over the prior year. Services revenue grew
to approximately one hundred billion dollars, with the install base of active
devices reaching an all-time high. Operating margin expanded year over year on
favorable product mix and operating leverage across geographic segments and we
ensure that this body of text is long enough to be retained as a meaningful chunk.</p>
</body></html>
"""


@pytest.fixture()
def sample_path(tmp_path: Path) -> Path:
    p = tmp_path / "sample-10k.html"
    p.write_text(SAMPLE_HTML, encoding="utf-8")
    return p


def test_parser_extracts_sections(sample_path: Path) -> None:
    chunks = parse_10k_html(sample_path, filing_id="AAPL-10-K-TEST", ticker="AAPL")
    assert chunks, "parser produced no chunks"
    sections = {c.section for c in chunks}
    assert {"BUSINESS", "RISK_FACTORS", "MD_AND_A"} <= sections


def test_parser_assigns_pages(sample_path: Path) -> None:
    chunks = parse_10k_html(sample_path, filing_id="AAPL-10-K-TEST", ticker="AAPL")
    pages = {c.page for c in chunks}
    assert min(pages) >= 1
    assert len(pages) >= 1
