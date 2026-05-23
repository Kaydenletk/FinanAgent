"""End-to-end ingestion: SEC fetch → parse → embed → Qdrant + Neo4j extract."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)

from finagent.config import get_settings
from finagent.ingestion.embeddings import Embedder
from finagent.ingestion.extractor import EntityExtractor
from finagent.ingestion.parser import parse_10k_html
from finagent.ingestion.sec_downloader import FilingFile, download_10k
from finagent.logging_setup import get_logger
from finagent.storage.neo4j_client import Neo4jClient
from finagent.storage.qdrant_client import ChunkPayload, QdrantStore
from finagent.storage.schema import ExtractionResult

log = get_logger(__name__)


@dataclass
class IngestionReport:
    ticker: str
    filing_id: str
    chunks: int
    entities: int
    relations: int


def ingest_ticker(ticker: str, *, limit: int = 1) -> list[IngestionReport]:
    files = download_10k(ticker, limit=limit)
    if not files:
        log.warning("No filings for %s", ticker)
        return []
    return [ingest_filing(f) for f in files]


def ingest_filing(f: FilingFile) -> IngestionReport:
    neo = Neo4jClient()
    qdr = QdrantStore()
    emb = Embedder()
    ext = EntityExtractor()

    neo.ensure_schema()
    qdr.ensure_collection()

    # 1) Parse → chunks
    chunks = parse_10k_html(f.path, filing_id=f.filing_id, ticker=f.ticker)
    if not chunks:
        log.warning("No chunks parsed from %s", f.path)
        return IngestionReport(f.ticker, f.filing_id, 0, 0, 0)

    # 2) Write Filing + Chunk skeleton to Neo4j
    neo.upsert_company(ticker=f.ticker, name=f.company_name)
    neo.upsert_filing(
        filing_id=f.filing_id,
        ticker=f.ticker,
        company_name=f.company_name,
        form_type=f.form_type,
        filed_at=f.filed_at,
        accession=f.accession,
    )
    for c in chunks:
        neo.upsert_chunk(
            chunk_id=c.chunk_id,
            filing_id=f.filing_id,
            page=c.page,
            section=c.section,
            text_preview=c.text[:240],
        )

    # 3) Embed + upsert into Qdrant
    log.info("Embedding %d chunks for %s", len(chunks), f.filing_id)
    vectors = emb.embed([c.text for c in chunks])
    payload = [
        ChunkPayload(
            chunk_id=c.chunk_id,
            filing_id=c.filing_id,
            ticker=c.ticker,
            page=c.page,
            section=c.section,
            text=c.text,
        )
        for c in chunks
    ]
    qdr.upsert_chunks(payload, vectors)

    # 4) Entity extraction (concurrent, only on rich sections)
    extractable = [c for c in chunks if ext.should_extract(c)]
    log.info("Extracting entities from %d / %d chunks", len(extractable), len(chunks))

    total_ent = 0
    total_rel = 0
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
    ) as bar:
        task = bar.add_task(f"Extract {f.ticker}", total=len(extractable))
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(ext.extract, c): c for c in extractable}
            for fut in as_completed(futures):
                c = futures[fut]
                try:
                    result: ExtractionResult = fut.result()
                except Exception as e:  # noqa: BLE001 — log and continue
                    log.warning("Extractor failed for %s: %s", c.chunk_id, e)
                    bar.update(task, advance=1)
                    continue
                for ent in result.entities:
                    neo.upsert_entity(ent, filing_id=f.filing_id)
                    total_ent += 1
                for rel in result.relations:
                    neo.upsert_relation(rel)
                    total_rel += 1
                bar.update(task, advance=1)

    report = IngestionReport(
        ticker=f.ticker,
        filing_id=f.filing_id,
        chunks=len(chunks),
        entities=total_ent,
        relations=total_rel,
    )
    log.info("Ingested %s — %s", f.filing_id, report)
    return report


def ingest_all() -> list[IngestionReport]:
    reports: list[IngestionReport] = []
    for t in get_settings().ticker_list:
        reports.extend(ingest_ticker(t, limit=1))
    return reports
