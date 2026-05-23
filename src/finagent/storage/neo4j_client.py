"""Neo4j client — driver wrapper + MERGE helpers + read queries."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from neo4j import Driver, GraphDatabase, Session

from finagent.config import get_settings
from finagent.logging_setup import get_logger
from finagent.storage.schema import (
    CONSTRAINTS,
    ExtractedEntity,
    ExtractedRelation,
)

log = get_logger(__name__)


class Neo4jClient:
    def __init__(self) -> None:
        s = get_settings()
        self._driver: Driver = GraphDatabase.driver(
            s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password)
        )
        self._database = s.neo4j_database

    def close(self) -> None:
        self._driver.close()

    @contextmanager
    def session(self) -> Session:  # type: ignore[misc]
        with self._driver.session(database=self._database) as session:
            yield session

    # ---- bootstrap ----
    def ensure_schema(self) -> None:
        with self.session() as s:
            for stmt in CONSTRAINTS:
                s.run(stmt)
        log.info("Neo4j schema constraints applied")

    def wipe(self) -> None:
        with self.session() as s:
            s.run("MATCH (n) DETACH DELETE n")
        log.warning("Neo4j wiped")

    # ---- write helpers ----
    def upsert_company(self, ticker: str, name: str) -> None:
        with self.session() as s:
            s.run(
                "MERGE (c:Company {name: $name}) SET c.ticker = $ticker",
                name=name,
                ticker=ticker,
            )

    def upsert_filing(
        self,
        filing_id: str,
        ticker: str,
        company_name: str,
        form_type: str,
        filed_at: str,
        accession: str,
    ) -> None:
        cypher = """
        MERGE (c:Company {name: $company_name})
          ON CREATE SET c.ticker = $ticker
        MERGE (f:Filing {id: $filing_id})
          SET f.form_type = $form_type,
              f.filed_at = $filed_at,
              f.accession = $accession,
              f.ticker = $ticker
        MERGE (c)-[:FILED]->(f)
        """
        with self.session() as s:
            s.run(
                cypher,
                filing_id=filing_id,
                ticker=ticker,
                company_name=company_name,
                form_type=form_type,
                filed_at=filed_at,
                accession=accession,
            )

    def upsert_chunk(
        self,
        chunk_id: str,
        filing_id: str,
        page: int,
        section: str,
        text_preview: str,
    ) -> None:
        cypher = """
        MATCH (f:Filing {id: $filing_id})
        MERGE (k:Chunk {id: $chunk_id})
          SET k.page = $page,
              k.section = $section,
              k.text_preview = $text_preview
        MERGE (f)-[:CONTAINS]->(k)
        """
        with self.session() as s:
            s.run(
                cypher,
                chunk_id=chunk_id,
                filing_id=filing_id,
                page=page,
                section=section,
                text_preview=text_preview,
            )

    def upsert_entity(self, ent: ExtractedEntity, filing_id: str) -> None:
        cypher = f"""
        MATCH (f:Filing {{id: $filing_id}})
        MERGE (e:{ent.label.value} {{name: $name}})
          SET e += $props
        MERGE (f)-[:CONTAINS]->(e)
        """
        with self.session() as s:
            s.run(cypher, filing_id=filing_id, name=ent.name, props=ent.properties)

    def upsert_relation(self, rel: ExtractedRelation) -> None:
        cypher = f"""
        MERGE (a:{rel.source_label.value} {{name: $src}})
        MERGE (b:{rel.target_label.value} {{name: $tgt}})
        MERGE (a)-[r:{rel.rel_type.value}]->(b)
          SET r += $props
        """
        if rel.evidence_chunk_id:
            cypher += " WITH r MATCH (k:Chunk {id: $chunk_id}) MERGE (k)-[:MENTIONS]->(b)"
        with self.session() as s:
            s.run(
                cypher,
                src=rel.source,
                tgt=rel.target,
                props=rel.properties,
                chunk_id=rel.evidence_chunk_id,
            )

    # ---- read helpers ----
    def run_cypher(self, cypher: str, **params: Any) -> list[dict[str, Any]]:
        with self.session() as s:
            res = s.run(cypher, **params)
            return [r.data() for r in res]

    def metrics_for_company(self, company_name: str, kind: str | None = None) -> list[dict]:
        cypher = """
        MATCH (c:Company {name: $name})-[r]->(m:Metric)
        WHERE $kind IS NULL OR m.kind = $kind
        RETURN type(r) AS rel, m.name AS metric, m.value AS value,
               m.unit AS unit, m.kind AS metric_kind
        """
        return self.run_cypher(cypher, name=company_name, kind=kind)

    def chunks_for_entity(self, entity_name: str, limit: int = 5) -> list[dict]:
        cypher = """
        MATCH (k:Chunk)-[:MENTIONS]->(e {name: $name})
        MATCH (f:Filing)-[:CONTAINS]->(k)
        RETURN k.id AS chunk_id, k.page AS page, k.section AS section,
               k.text_preview AS preview, f.id AS filing_id, f.ticker AS ticker
        LIMIT $limit
        """
        return self.run_cypher(cypher, name=entity_name, limit=limit)
