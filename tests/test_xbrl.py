"""Unit tests for XBRL ingestion module — no network calls, fakes edgartools.

Strategy:
  * Build fake `FinancialFact` and `EntityFacts`/`Company` objects matching
    the surface our code actually touches (`facts.query().by_concept(...).
    by_fiscal_period("FY").latest(1)`).
  * Monkeypatch `from edgar import Company` inside `xbrl.pull_company_facts`
    via the module's namespace.
  * Assert canonicalization, latest-year-wins, ticker prefixing, and
    Neo4j write payload shape (via a stub client).
"""
from __future__ import annotations

import sys
import types
from dataclasses import dataclass

import pytest

from finagent.ingestion import xbrl
from finagent.ingestion.xbrl import PulledFact, XbrlReport, _fact_to_pulled
from finagent.storage.schema import RelType


# --------------------------------------------------------------------------- #
# Stub FinancialFact / Query / Company                                        #
# --------------------------------------------------------------------------- #
@dataclass
class _StubFact:
    concept: str
    value: float
    fiscal_year: int
    fiscal_period: str = "FY"
    period_end: str = "2025-09-27"
    accession: str = "0000320193-25-000001"
    filing_date: str = "2025-10-31"
    is_audited: bool = True
    data_quality: str = "high"
    confidence_score: float = 0.95
    unit: str = "USD"

    # Match edgartools FinancialFact attrs used by _fact_to_pulled
    @property
    def numeric_value(self) -> float:
        return self.value


class _Query:
    def __init__(self, store: dict[str, list[_StubFact]]) -> None:
        self._store = store
        self._concept: str | None = None
        self._period: str | None = None

    def by_concept(self, c: str) -> _Query:
        self._concept = c
        return self

    def by_fiscal_period(self, p: str) -> _Query:
        self._period = p
        return self

    def latest(self, n: int) -> list[_StubFact]:
        if not self._concept:
            return []
        facts = list(self._store.get(self._concept, []))
        if self._period:
            facts = [f for f in facts if f.fiscal_period == self._period]
        facts.sort(key=lambda f: f.fiscal_year, reverse=True)
        return facts[:n]


class _EntityFacts:
    def __init__(self, store: dict[str, list[_StubFact]]) -> None:
        self._store = store

    def query(self) -> _Query:
        return _Query(self._store)


class _StubCompany:
    def __init__(self, ticker: str, name: str, store: dict[str, list[_StubFact]]) -> None:
        self._ticker = ticker
        self.name = name
        self.cik = "0000000001"
        self.facts = _EntityFacts(store)


# --------------------------------------------------------------------------- #
# Fixtures                                                                    #
# --------------------------------------------------------------------------- #
@pytest.fixture()
def patch_edgar(monkeypatch: pytest.MonkeyPatch):
    """Install an `edgar` module stub so `from edgar import Company` works."""

    def _factory(store: dict[str, list[_StubFact]], *, name: str = "Apple Inc."):
        edgar_mod = types.ModuleType("edgar")

        def _company(ticker: str) -> _StubCompany:
            return _StubCompany(ticker, name, store)

        edgar_mod.Company = _company  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "edgar", edgar_mod)

    return _factory


# --------------------------------------------------------------------------- #
# _fact_to_pulled — pure mapping                                              #
# --------------------------------------------------------------------------- #
def test_fact_to_pulled_extracts_all_provenance_fields() -> None:
    spec = xbrl.CONCEPTS[0]  # us-gaap:Revenues -> total_revenue
    sf = _StubFact(concept=spec.us_gaap, value=383_300_000_000, fiscal_year=2025)
    pf = _fact_to_pulled(sf, spec)
    assert pf is not None
    assert pf.canonical == "total_revenue"
    assert pf.value == 383_300_000_000
    assert pf.fiscal_year == 2025
    assert pf.is_audited is True
    assert pf.confidence_score == 0.95
    assert pf.rel_type == RelType.HAS_REVENUE


def test_fact_to_pulled_drops_non_numeric() -> None:
    spec = xbrl.CONCEPTS[0]
    # Non-coercible value (None instead of float) returns None.
    bad = _StubFact(concept=spec.us_gaap, value=None, fiscal_year=2025)  # type: ignore[arg-type]
    assert _fact_to_pulled(bad, spec) is None


# --------------------------------------------------------------------------- #
# pull_company_facts — alias resolution + latest-year-wins                    #
# --------------------------------------------------------------------------- #
def test_pull_picks_latest_fiscal_year_across_aliases(patch_edgar) -> None:
    """AAPL stopped tagging `us-gaap:Revenues` in 2019 and switched to
    `RevenueFromContractWithCustomerExcludingAssessedTax`. Pull must prefer
    the newer concept's FY2025 fact, not the stale FY2018 from the older tag.
    """
    store = {
        "us-gaap:Revenues": [
            _StubFact("us-gaap:Revenues", 265_595_000_000, fiscal_year=2018),
        ],
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax": [
            _StubFact(
                "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                383_285_000_000, fiscal_year=2025,
            ),
        ],
    }
    patch_edgar(store, name="Apple Inc.")

    report = xbrl.pull_company_facts("AAPL")
    revenue = [p for p in report.pulled if p.canonical == "total_revenue"]
    assert len(revenue) == 1
    assert revenue[0].fiscal_year == 2025
    assert revenue[0].value == 383_285_000_000


def test_pull_skips_concepts_with_no_facts(patch_edgar) -> None:
    """Tesla doesn't currently report `us-gaap:LongTermDebtNoncurrent`.
    The pull must NOT include a None fact for that canonical.
    """
    store = {
        "us-gaap:LongTermDebt": [
            _StubFact("us-gaap:LongTermDebt", 5_400_000_000, fiscal_year=2025),
        ],
    }
    patch_edgar(store, name="Tesla, Inc.")
    report = xbrl.pull_company_facts("TSLA")
    canonicals = {p.canonical for p in report.pulled}
    assert "long_term_debt" in canonicals
    assert "long_term_debt_noncurrent" not in canonicals


def test_pull_returns_empty_when_no_concepts_match(patch_edgar) -> None:
    patch_edgar({}, name="Stub Co.")
    report = xbrl.pull_company_facts("STUB")
    assert report.pulled == []
    assert report.ticker == "STUB"


# --------------------------------------------------------------------------- #
# Metric name — ticker prefix + fiscal year                                   #
# --------------------------------------------------------------------------- #
def test_metric_name_includes_ticker_prefix() -> None:
    spec = xbrl.CONCEPTS[0]
    pf = PulledFact(
        concept=spec.us_gaap, canonical="total_revenue", kind="revenue",
        rel_type=RelType.HAS_REVENUE, value=1.0, unit="USD",
        fiscal_year=2025, fiscal_period="FY", period_end=None,
        accession=None, filing_date=None, is_audited=True,
        data_quality="high", confidence_score=1.0,
    )
    assert pf.metric_name("AAPL") == "AAPL_total_revenue_2025"
    assert pf.metric_name("MSFT") == "MSFT_total_revenue_2025"


def test_metric_name_omits_year_when_missing() -> None:
    spec = xbrl.CONCEPTS[0]
    pf = PulledFact(
        concept=spec.us_gaap, canonical="total_revenue", kind="revenue",
        rel_type=RelType.HAS_REVENUE, value=1.0, unit="USD",
        fiscal_year=None, fiscal_period=None, period_end=None,
        accession=None, filing_date=None, is_audited=False,
        data_quality="medium", confidence_score=0.5,
    )
    assert pf.metric_name("TSLA") == "TSLA_total_revenue"


# --------------------------------------------------------------------------- #
# XbrlReport.summary                                                          #
# --------------------------------------------------------------------------- #
def test_summary_counts_by_kind() -> None:
    def _pf(canon: str, kind: str, rel: RelType) -> PulledFact:
        return PulledFact(
            concept=f"us-gaap:{canon}", canonical=canon, kind=kind, rel_type=rel,
            value=1.0, unit="USD", fiscal_year=2025, fiscal_period="FY",
            period_end=None, accession=None, filing_date=None,
            is_audited=True, data_quality="high", confidence_score=1.0,
        )
    r = XbrlReport(
        ticker="AAPL", company="Apple Inc.",
        pulled=[
            _pf("total_revenue", "revenue", RelType.HAS_REVENUE),
            _pf("net_income", "revenue", RelType.HAS_REVENUE),
            _pf("total_assets", "asset", RelType.HAS_ASSET),
        ],
    )
    assert r.summary() == {"revenue": 2, "asset": 1}
