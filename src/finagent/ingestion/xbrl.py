"""XBRL-grounded numeric ingestion via the SEC EDGAR CompanyFacts API.

Why this exists
---------------
Production research shows XBRL-formatted data cuts financial scaling errors
from ~8 % to 0.11 % vs. raw text extraction (see arXiv 2510.24402).
FinAgent previously asked an LLM to extract dollar amounts from 10-K prose,
which is the single largest source of audit-time discrepancies.

This module replaces LLM extraction for any quantitative claim that exists
in XBRL — every `Metric` node it writes is provenance-tagged with the SEC
accession number, filing date, and fiscal year, and carries `is_audited`
and `data_quality` flags so the audit node can short-circuit verification
for ground-truth values.

Public entry point
------------------
    pull_company_facts(ticker) -> XbrlReport
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from finagent.config import get_settings
from finagent.logging_setup import get_logger
from finagent.storage.neo4j_client import Neo4jClient
from finagent.storage.schema import (
    ExtractedEntity,
    ExtractedRelation,
    NodeLabel,
    RelType,
)

if TYPE_CHECKING:
    from edgar.entity.entity_facts import FinancialFact

log = get_logger(__name__)


# --------------------------------------------------------------------------- #
# Concept canonicalization                                                    #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ConceptSpec:
    us_gaap: str                  # raw concept tag, e.g. "us-gaap:LongTermDebtNoncurrent"
    canonical: str                # short human name, e.g. "long_term_debt"
    kind: str                     # revenue|liability|asset|expense|eps|cash
    rel_type: RelType


# Ordered list — first match wins per (canonical, ticker).
# Some issuers tag revenue under different concepts (e.g. AAPL uses
# `RevenueFromContractWithCustomerExcludingAssessedTax`, MSFT uses `Revenues`).
CONCEPTS: tuple[ConceptSpec, ...] = (
    ConceptSpec("us-gaap:Revenues",                                    "total_revenue",  "revenue",   RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                                                                       "total_revenue",  "revenue",   RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:NetIncomeLoss",                               "net_income",     "revenue",   RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:OperatingIncomeLoss",                         "operating_income","revenue",  RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:GrossProfit",                                 "gross_profit",   "revenue",   RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:Assets",                                      "total_assets",   "asset",     RelType.HAS_ASSET),
    ConceptSpec("us-gaap:Liabilities",                                 "total_liabilities","liability",RelType.HAS_LIABILITY),
    ConceptSpec("us-gaap:LongTermDebt",                                "long_term_debt", "liability", RelType.HAS_LIABILITY),
    ConceptSpec("us-gaap:LongTermDebtNoncurrent",                      "long_term_debt_noncurrent","liability", RelType.HAS_LIABILITY),
    ConceptSpec("us-gaap:CashAndCashEquivalentsAtCarryingValue",       "cash_and_equivalents","asset",RelType.HAS_ASSET),
    ConceptSpec("us-gaap:StockholdersEquity",                          "stockholders_equity","asset", RelType.HAS_ASSET),
    ConceptSpec("us-gaap:EarningsPerShareDiluted",                     "eps_diluted",    "eps",       RelType.HAS_REVENUE),
    ConceptSpec("us-gaap:ResearchAndDevelopmentExpense",               "r_and_d_expense","expense",   RelType.HAS_EXPENSE),
)


# --------------------------------------------------------------------------- #
# Pulled-fact value object                                                    #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PulledFact:
    concept: str                  # us-gaap tag
    canonical: str                # short name (e.g. "total_revenue")
    kind: str                     # liability|revenue|asset|expense|eps
    rel_type: RelType
    value: float
    unit: str
    fiscal_year: int | None
    fiscal_period: str | None     # e.g. "FY"
    period_end: str | None        # ISO date
    accession: str | None
    filing_date: str | None
    is_audited: bool
    data_quality: str
    confidence_score: float

    def metric_name(self, ticker: str) -> str:
        """Globally unique Metric node name — Neo4j `Metric.name` constraint
        is on `name` alone, so the ticker must be embedded here to avoid
        collisions across companies."""
        parts = [ticker.upper(), self.canonical]
        if self.fiscal_year:
            parts.append(str(self.fiscal_year))
        return "_".join(parts)


@dataclass
class XbrlReport:
    ticker: str
    company: str
    pulled: list[PulledFact] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        kinds: dict[str, int] = {}
        for f in self.pulled:
            kinds[f.kind] = kinds.get(f.kind, 0) + 1
        return kinds


# --------------------------------------------------------------------------- #
# Pull                                                                        #
# --------------------------------------------------------------------------- #
def _ensure_edgar_identity() -> None:
    """edgartools refuses calls without an Identity. Mirror our settings."""
    if "EDGAR_IDENTITY" in os.environ:
        return
    os.environ["EDGAR_IDENTITY"] = get_settings().sec_user_agent


def _fact_to_pulled(fact: FinancialFact, spec: ConceptSpec) -> PulledFact | None:
    val = getattr(fact, "numeric_value", None) or getattr(fact, "value", None)
    if val is None:
        return None
    try:
        val = float(val)
    except (TypeError, ValueError):
        return None
    return PulledFact(
        concept=fact.concept,
        canonical=spec.canonical,
        kind=spec.kind,
        rel_type=spec.rel_type,
        value=val,
        unit=str(getattr(fact, "unit", "USD") or "USD"),
        fiscal_year=getattr(fact, "fiscal_year", None),
        fiscal_period=getattr(fact, "fiscal_period", None),
        period_end=str(fact.period_end) if getattr(fact, "period_end", None) else None,
        accession=getattr(fact, "accession", None),
        filing_date=str(fact.filing_date) if getattr(fact, "filing_date", None) else None,
        is_audited=bool(getattr(fact, "is_audited", False)),
        data_quality=str(getattr(fact, "data_quality", "")),
        confidence_score=float(getattr(fact, "confidence_score", 0.0) or 0.0),
    )


def pull_company_facts(ticker: str) -> XbrlReport:
    """Pull canonical XBRL facts for one ticker.

    Strategy: per canonical name, walk all aliased us-gaap concepts and pick the
    fact with the **most recent fiscal_year** (FY period only). We deliberately
    avoid `get_annual_fact()` because it returns the most recent *available*
    fact for the literal concept — which is stale when an issuer migrates
    concepts mid-history (e.g. Apple stopped tagging `us-gaap:Revenues` in
    FY2019, so that helper returns the FY2018 figure forever).

    Network-dependent (hits data.sec.gov). Free + no API key.
    """
    _ensure_edgar_identity()
    # Local import keeps edgartools out of the import path for unit tests that
    # don't need it (e.g. parser tests).
    from edgar import Company

    company = Company(ticker)
    facts = company.facts
    log.info("Pulling XBRL facts for %s (CIK %s)", ticker, getattr(company, "cik", "?"))

    # Map canonical -> best PulledFact seen so far (highest fiscal_year wins).
    best: dict[str, PulledFact] = {}
    for spec in CONCEPTS:
        try:
            results = (
                facts.query()
                .by_concept(spec.us_gaap)
                .by_fiscal_period("FY")
                .latest(1)
            )
        except Exception as e:  # noqa: BLE001
            log.debug("query(%s) raised %s", spec.us_gaap, e)
            continue
        if not results:
            continue
        pf = _fact_to_pulled(results[0], spec)
        if pf is None:
            continue
        prior = best.get(spec.canonical)
        if prior is None or (pf.fiscal_year or 0) > (prior.fiscal_year or 0):
            best[spec.canonical] = pf

    return XbrlReport(
        ticker=ticker.upper(),
        company=getattr(company, "name", ticker.upper()) or ticker.upper(),
        pulled=list(best.values()),
    )


# --------------------------------------------------------------------------- #
# Write into Neo4j                                                            #
# --------------------------------------------------------------------------- #
def write_to_neo4j(report: XbrlReport, *, filing_id: str | None = None) -> int:
    """Persist the pulled facts as Metric nodes + (Company)-[rel]->(Metric) edges.

    Returns the number of metric/relation pairs written.
    """
    neo = Neo4jClient()
    neo.ensure_schema()

    neo.upsert_company(ticker=report.ticker, name=report.company)
    # Use a synthetic filing id if none supplied — XBRL provenance lives on the
    # Metric properties already.
    if filing_id is None:
        filing_id = f"{report.ticker}-xbrl"
        first_accession = next(
            (f.accession for f in report.pulled if f.accession), "xbrl-companyfacts"
        )
        first_filed = next(
            (f.filing_date for f in report.pulled if f.filing_date), "1970-01-01"
        )
        neo.upsert_filing(
            filing_id=filing_id, ticker=report.ticker, company_name=report.company,
            form_type="10-K", filed_at=first_filed, accession=first_accession,
        )

    written = 0
    for f in report.pulled:
        name = f.metric_name(report.ticker)
        props: dict[str, str | float | int | bool] = {
            "value": f.value,
            "unit": f.unit,
            "kind": f.kind,
            "concept": f.concept,
            "ticker": report.ticker,
            "canonical": f.canonical,
            "fiscal_year": f.fiscal_year or 0,
            "fiscal_period": f.fiscal_period or "",
            "period_end": f.period_end or "",
            "accession": f.accession or "",
            "filing_date": f.filing_date or "",
            "is_audited": f.is_audited,
            "data_quality": f.data_quality,
            "confidence_score": f.confidence_score,
            "provenance": "xbrl",
        }
        entity = ExtractedEntity(
            name=name, label=NodeLabel.METRIC, properties=props,
        )
        neo.upsert_entity(entity, filing_id=filing_id)

        relation = ExtractedRelation(
            source=report.company, source_label=NodeLabel.COMPANY,
            target=name, target_label=NodeLabel.METRIC,
            rel_type=f.rel_type, properties={"provenance": "xbrl"},
        )
        neo.upsert_relation(relation)
        written += 1

    log.info(
        "Wrote %d XBRL-grounded metrics for %s (%s)",
        written, report.ticker, report.summary(),
    )
    return written


def ingest_ticker(ticker: str) -> XbrlReport:
    """Convenience: pull + write in one call."""
    report = pull_company_facts(ticker)
    write_to_neo4j(report)
    return report


def ingest_all(tickers: list[str] | None = None) -> list[XbrlReport]:
    targets = tickers or get_settings().ticker_list
    return [ingest_ticker(t) for t in targets]
