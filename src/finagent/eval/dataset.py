"""Hand-curated eval set for FinAgent.

Each item has:
- question
- expected_ticker (optional)
- reference: gold answer string (used by Ragas answer_correctness)
- gold_metrics: list of (entity, value, unit, kind) tuples used for our
  deterministic hallucination check.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvalItem:
    question: str
    expected_ticker: str | None
    reference: str
    gold_metrics: list[dict] = field(default_factory=list)


DATASET: list[EvalItem] = [
    EvalItem(
        question="What is Apple's total long-term debt and which sections discuss it?",
        expected_ticker="AAPL",
        reference=(
            "Apple's long-term debt is disclosed in Item 7 (MD&A) and Item 8 "
            "(Financial Statements) of its 10-K. The value is the long-term "
            "portion of term debt reported on the consolidated balance sheet."
        ),
    ),
    EvalItem(
        question="Who audits Microsoft and where is it disclosed?",
        expected_ticker="MSFT",
        reference=(
            "Microsoft's independent registered public accounting firm is "
            "Deloitte & Touche LLP, disclosed in Item 14 (Principal Accountant "
            "Fees and Services) and the Report of Independent Registered Public "
            "Accounting Firm."
        ),
    ),
    EvalItem(
        question="Summarize Tesla's main risk factors related to supply chain.",
        expected_ticker="TSLA",
        reference=(
            "Tesla's 10-K Item 1A discusses supply chain risks including "
            "battery cell supply dependence, raw material price volatility "
            "(lithium, nickel, cobalt), and geopolitical exposure."
        ),
    ),
    EvalItem(
        question="What is the trend of Apple's revenue based on its most recent 10-K?",
        expected_ticker="AAPL",
        reference=(
            "Apple reports total net sales by segment and product category in "
            "its 10-K. The MD&A section describes year-over-year revenue "
            "changes and the drivers behind them."
        ),
    ),
    EvalItem(
        question="Which institutions are mentioned as managing Microsoft's debt instruments?",
        expected_ticker="MSFT",
        reference=(
            "Microsoft's 10-K discloses lead underwriters and trustees for its "
            "debt issuances in Item 8 notes and exhibits."
        ),
    ),
]
