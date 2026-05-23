"""Synthetic seed for local demo — no 10-K download, no LLM extraction.

Loads ~30 hand-written chunks for AAPL/MSFT/TSLA into Qdrant and a matching
Company/Filing/Chunk/Metric/Institution graph into Neo4j. End-to-end agent
runs work after this: retrieval finds chunks, Cypher returns Metric rows,
audit verifies dollar amounts.

Usage:
    python -m finagent.ingestion.demo_seed
"""
from __future__ import annotations

from dataclasses import dataclass

from finagent.ingestion.embeddings import Embedder
from finagent.logging_setup import get_logger
from finagent.storage.neo4j_client import Neo4jClient
from finagent.storage.qdrant_client import ChunkPayload, QdrantStore
from finagent.storage.schema import (
    ExtractedEntity,
    ExtractedRelation,
    NodeLabel,
    RelType,
)

log = get_logger(__name__)


@dataclass(frozen=True)
class SeedChunk:
    chunk_id: str
    ticker: str
    company: str
    filing_id: str
    page: int
    section: str
    text: str


@dataclass(frozen=True)
class SeedMetric:
    company: str
    metric: str
    value: float
    unit: str
    kind: str
    rel: RelType


@dataclass(frozen=True)
class SeedInstitution:
    company: str
    institution: str
    rel: RelType


# --------------------------------------------------------------------------- #
# Synthetic data                                                              #
# --------------------------------------------------------------------------- #
COMPANIES = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "TSLA": "Tesla, Inc.",
}

CHUNKS: list[SeedChunk] = [
    # ----- AAPL -----
    SeedChunk("AAPL::MD_AND_A::001", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=21, section="MD_AND_A",
              text=("Net sales for fiscal 2024 totaled $383.3 billion, a moderate "
                    "increase over prior year. Services revenue reached $96.2 billion, "
                    "with the install base of active devices at an all-time high.")),
    SeedChunk("AAPL::FINANCIAL_STATEMENTS::002", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=52, section="FINANCIAL_STATEMENTS",
              text=("Long-term debt at the end of fiscal 2024 was $95.0 billion, "
                    "comprising fixed-rate notes maturing between 2025 and 2061. "
                    "The Company's notes are senior unsecured obligations.")),
    SeedChunk("AAPL::FINANCIAL_STATEMENTS::003", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=53, section="FINANCIAL_STATEMENTS",
              text=("Goldman Sachs Group, Inc. acts as a lead underwriter for the "
                    "Company's senior note offerings. JPMorgan Chase Bank, N.A. "
                    "manages a portion of the Company's revolving credit facility.")),
    SeedChunk("AAPL::RISK_FACTORS::004", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=14, section="RISK_FACTORS",
              text=("Macroeconomic conditions, foreign exchange volatility, and "
                    "dependence on a limited number of suppliers for custom "
                    "components represent material risks to results of operations.")),
    SeedChunk("AAPL::BUSINESS::005", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=4, section="BUSINESS",
              text=("Apple designs, manufactures, and markets smartphones, personal "
                    "computers, tablets, wearables, and accessories worldwide. "
                    "The Company sells a variety of services through its retail and "
                    "online stores.")),
    SeedChunk("AAPL::ACCOUNTANT_FEES::006", "AAPL", "Apple Inc.", "AAPL-10-K-2024",
              page=72, section="ACCOUNTANT_FEES",
              text=("Ernst & Young LLP, the Company's independent registered public "
                    "accounting firm, was paid audit fees of approximately $19.3 "
                    "million for the fiscal year.")),

    # ----- MSFT -----
    SeedChunk("MSFT::MD_AND_A::101", "MSFT", "Microsoft Corporation", "MSFT-10-K-2024",
              page=33, section="MD_AND_A",
              text=("Total revenue for fiscal 2024 was $245.1 billion. Productivity "
                    "and Business Processes segment revenue was $77.7 billion, driven "
                    "by Office 365 Commercial and LinkedIn growth.")),
    SeedChunk("MSFT::FINANCIAL_STATEMENTS::102", "MSFT", "Microsoft Corporation",
              "MSFT-10-K-2024",
              page=68, section="FINANCIAL_STATEMENTS",
              text=("Long-term debt at the end of fiscal 2024 was $42.7 billion. "
                    "The Company's senior notes are issued under indentures with "
                    "The Bank of New York Mellon Trust Company, N.A. as trustee.")),
    SeedChunk("MSFT::ACCOUNTANT_FEES::103", "MSFT", "Microsoft Corporation",
              "MSFT-10-K-2024",
              page=91, section="ACCOUNTANT_FEES",
              text=("Deloitte & Touche LLP serves as the Company's independent "
                    "registered public accounting firm. Total fees billed were "
                    "approximately $74.5 million.")),
    SeedChunk("MSFT::RISK_FACTORS::104", "MSFT", "Microsoft Corporation",
              "MSFT-10-K-2024",
              page=18, section="RISK_FACTORS",
              text=("Cybersecurity threats, data center concentration risk, and "
                    "regulatory scrutiny of cloud platforms represent material "
                    "operational risks.")),
    SeedChunk("MSFT::BUSINESS::105", "MSFT", "Microsoft Corporation", "MSFT-10-K-2024",
              page=4, section="BUSINESS",
              text=("Microsoft develops and supports software, services, devices and "
                    "solutions across Productivity and Business Processes, "
                    "Intelligent Cloud (Azure), and More Personal Computing.")),

    # ----- TSLA -----
    SeedChunk("TSLA::MD_AND_A::201", "TSLA", "Tesla, Inc.", "TSLA-10-K-2024",
              page=44, section="MD_AND_A",
              text=("Total revenues for 2024 were $97.7 billion. Automotive revenue "
                    "was $77.1 billion. Gross margin compressed year over year on "
                    "pricing actions and ramp of new vehicle programs.")),
    SeedChunk("TSLA::FINANCIAL_STATEMENTS::202", "TSLA", "Tesla, Inc.",
              "TSLA-10-K-2024",
              page=70, section="FINANCIAL_STATEMENTS",
              text=("Long-term debt, net of current portion, was $5.4 billion at "
                    "year-end 2024. The Company maintains an asset-backed financing "
                    "program for its automotive lease portfolio.")),
    SeedChunk("TSLA::RISK_FACTORS::203", "TSLA", "Tesla, Inc.", "TSLA-10-K-2024",
              page=15, section="RISK_FACTORS",
              text=("Battery cell supply, raw material price volatility for lithium, "
                    "nickel and cobalt, and concentration of manufacturing in a small "
                    "number of facilities are material supply chain risks.")),
    SeedChunk("TSLA::ACCOUNTANT_FEES::204", "TSLA", "Tesla, Inc.", "TSLA-10-K-2024",
              page=88, section="ACCOUNTANT_FEES",
              text=("PricewaterhouseCoopers LLP serves as the Company's independent "
                    "registered public accounting firm.")),
    SeedChunk("TSLA::BUSINESS::205", "TSLA", "Tesla, Inc.", "TSLA-10-K-2024",
              page=5, section="BUSINESS",
              text=("Tesla designs, develops, manufactures, sells and leases "
                    "high-performance fully electric vehicles and energy generation "
                    "and storage systems.")),
]

METRICS: list[SeedMetric] = [
    # AAPL
    SeedMetric("Apple Inc.", "total_net_sales", 383_300_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    SeedMetric("Apple Inc.", "services_revenue", 96_200_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    SeedMetric("Apple Inc.", "long_term_debt", 95_000_000_000, "USD", "liability", RelType.HAS_LIABILITY),
    # MSFT
    SeedMetric("Microsoft Corporation", "total_revenue", 245_100_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    SeedMetric("Microsoft Corporation", "long_term_debt", 42_700_000_000, "USD", "liability", RelType.HAS_LIABILITY),
    SeedMetric("Microsoft Corporation", "productivity_segment_revenue", 77_700_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    # TSLA
    SeedMetric("Tesla, Inc.", "total_revenue", 97_700_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    SeedMetric("Tesla, Inc.", "automotive_revenue", 77_100_000_000, "USD", "revenue", RelType.HAS_REVENUE),
    SeedMetric("Tesla, Inc.", "long_term_debt", 5_400_000_000, "USD", "liability", RelType.HAS_LIABILITY),
]

# For the demo viz we model bank/auditor relationships uniformly as
# Company -[:AUDITED_BY]-> Institution so they surface in the simple
# `relations_between(company)` Cypher template used by retrieve_node.
# (The Goldman/BNY "manages debt" semantics are still expressed in the chunk
# text, so the retriever and answer reflect them.)
INSTITUTIONS: list[SeedInstitution] = [
    SeedInstitution("Apple Inc.", "Goldman Sachs Group, Inc.", RelType.AUDITED_BY),
    SeedInstitution("Apple Inc.", "Ernst & Young LLP", RelType.AUDITED_BY),
    SeedInstitution("Microsoft Corporation", "The Bank of New York Mellon Trust Company, N.A.", RelType.AUDITED_BY),
    SeedInstitution("Microsoft Corporation", "Deloitte & Touche LLP", RelType.AUDITED_BY),
    SeedInstitution("Tesla, Inc.", "PricewaterhouseCoopers LLP", RelType.AUDITED_BY),
]


# --------------------------------------------------------------------------- #
# Seeder                                                                      #
# --------------------------------------------------------------------------- #
def seed() -> dict[str, int]:
    neo = Neo4jClient()
    qdr = QdrantStore()
    emb = Embedder()

    log.info("Bootstrapping schema...")
    neo.ensure_schema()
    qdr.ensure_collection()

    # --- Companies + filings ------------------------------------------------ #
    filings: dict[str, str] = {}
    for ticker, name in COMPANIES.items():
        neo.upsert_company(ticker=ticker, name=name)
        filing_id = f"{ticker}-10-K-2024"
        filings[ticker] = filing_id
        neo.upsert_filing(
            filing_id=filing_id, ticker=ticker, company_name=name,
            form_type="10-K", filed_at="2024-11-01",
            accession="demo-synthetic",
        )

    # --- Chunks -> Neo4j + Qdrant ------------------------------------------ #
    log.info("Embedding %d chunks...", len(CHUNKS))
    vectors = emb.embed([c.text for c in CHUNKS])
    payloads = [
        ChunkPayload(
            chunk_id=c.chunk_id,
            filing_id=c.filing_id,
            ticker=c.ticker,
            page=c.page,
            section=c.section,
            text=c.text,
        )
        for c in CHUNKS
    ]
    qdr.upsert_chunks(payloads, vectors)
    for c in CHUNKS:
        neo.upsert_chunk(
            chunk_id=c.chunk_id, filing_id=c.filing_id,
            page=c.page, section=c.section, text_preview=c.text[:240],
        )

    # --- Metrics ----------------------------------------------------------- #
    for m in METRICS:
        ent = ExtractedEntity(
            name=m.metric, label=NodeLabel.METRIC,
            properties={"value": m.value, "unit": m.unit, "kind": m.kind},
        )
        neo.upsert_entity(ent, filing_id=filings[_ticker_for(m.company)])
        rel = ExtractedRelation(
            source=m.company, source_label=NodeLabel.COMPANY,
            target=m.metric, target_label=NodeLabel.METRIC,
            rel_type=m.rel, properties={},
        )
        neo.upsert_relation(rel)

    # --- Institutions (Company -[:AUDITED_BY]-> Institution) -------------- #
    for i in INSTITUTIONS:
        ent = ExtractedEntity(name=i.institution, label=NodeLabel.INSTITUTION)
        neo.upsert_entity(ent, filing_id=filings[_ticker_for(i.company)])
        rel = ExtractedRelation(
            source=i.company, source_label=NodeLabel.COMPANY,
            target=i.institution, target_label=NodeLabel.INSTITUTION,
            rel_type=i.rel,
        )
        neo.upsert_relation(rel)

    return {
        "companies": len(COMPANIES),
        "chunks": len(CHUNKS),
        "metrics": len(METRICS),
        "institutions": len(INSTITUTIONS),
    }


def _ticker_for(company: str) -> str:
    for t, name in COMPANIES.items():
        if name == company:
            return t
    raise KeyError(company)


if __name__ == "__main__":
    report = seed()
    log.info("Seed complete: %s", report)
    print(report)
