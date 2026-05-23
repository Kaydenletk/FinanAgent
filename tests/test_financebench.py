"""Unit tests for FinanceBench scoring primitives — no network, no agent."""
from __future__ import annotations

import pytest

from finagent.eval.financebench import (
    exact_string_match,
    extract_numbers,
    numeric_match,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$1577.00", [1577.00]),
        ("$1,577.00", [1577.00]),
        ("$1,577 million", [1577 * 1e6]),
        ("$3.4 billion", [3.4e9]),
        ("Revenue grew 12.5% YoY", [12.5]),
        ("net income of $5,363 (Millions)", [5363.0]),  # parenthetical scale not detected
        ("No numbers here.", []),
    ],
)
def test_extract_numbers(text: str, expected: list[float]) -> None:
    assert extract_numbers(text)[: len(expected)] == expected


def test_numeric_match_within_tolerance() -> None:
    assert numeric_match("$1577.00", "We found capex of $1,577 million for FY18.")
    # FinanceBench answers commonly use one scale, agent answers another:
    assert numeric_match("$1.577 billion", "The capex was $1577 million.")
    assert numeric_match("$1577.00", "approximately $1,580 million")  # 0.19 % off


def test_numeric_match_rejects_wrong_magnitude() -> None:
    assert not numeric_match("$1577.00", "Capex was $50 billion.")
    assert not numeric_match("$1577.00", "There is no numeric answer.")


def test_exact_string_match_normalizes_whitespace_and_currency() -> None:
    assert exact_string_match("$1577.00", "The answer is $1,577.00 for FY2018.")
    assert exact_string_match("12.5%", "Revenue grew 12.5% YoY.")
    assert not exact_string_match("$1577.00", "The answer is $1500.00.")
