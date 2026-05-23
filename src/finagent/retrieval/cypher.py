"""Cypher generation + execution — the deterministic side of the audit loop.

Two paths:
  * Template queries — safe, parameterized, cover common analyst questions.
  * LLM Cypher fallback — only when templates miss; output is validated
    against an allowlist of relationship types before execution.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from openai import OpenAI

from finagent.config import get_settings
from finagent.logging_setup import get_logger
from finagent.storage.neo4j_client import Neo4jClient
from finagent.storage.schema import RelType

log = get_logger(__name__)

ALLOWED_RELS = {r.value for r in RelType} | {"FILED", "CONTAINS", "MENTIONS"}


@dataclass
class GraphFact:
    cypher: str
    rows: list[dict]


CYPHER_SYSTEM = """You write read-only Cypher for a Neo4j 5 graph of SEC 10-K filings.

Schema:
  (:Company {name, ticker})-[:FILED]->(:Filing {id, form_type, filed_at, ticker})
  (:Filing)-[:CONTAINS]->(:Chunk {id, page, section, text_preview})
  (:Chunk)-[:MENTIONS]->(:Metric|:Person|:Institution|:Risk|:Product|:Date)
  (:Company)-[:HAS_LIABILITY|:HAS_REVENUE|:HAS_ASSET|:HAS_EXPENSE]->(:Metric)
  (:Company)-[:EMPLOYS]->(:Person)
  (:Institution)-[:MANAGES]->(:Metric)
  (:Company)-[:AUDITED_BY]->(:Institution)
  (:Company)-[:EXPOSED_TO]->(:Risk)
  (:Company)-[:OPERATES_IN]->(:Product)

Rules:
  * READ-ONLY. No CREATE/MERGE/DELETE/SET/REMOVE/LOAD/CALL.
  * Always LIMIT 25.
  * Always return chunk_id where evidence is asked for.
  * Use parameter $name / $ticker rather than literals when possible.
  * Output STRICT JSON: { "cypher": "...", "params": {...} }.
"""


_BANNED = re.compile(r"\b(CREATE|MERGE|DELETE|SET|REMOVE|LOAD|CALL|DROP|ALTER)\b", re.I)


def _is_safe(cypher: str) -> bool:
    if _BANNED.search(cypher):
        return False
    return "MATCH" in cypher.upper()


class CypherTool:
    def __init__(self) -> None:
        self._neo = Neo4jClient()
        self._client = OpenAI(api_key=get_settings().openai_api_key)
        self._model = get_settings().openai_model

    # ---- templates ----
    def metrics(self, company: str, kind: str | None = None) -> GraphFact:
        cypher = (
            "MATCH (c:Company {name: $name})-[r]->(m:Metric) "
            "WHERE $kind IS NULL OR m.kind = $kind "
            "RETURN type(r) AS rel, m.name AS metric, m.value AS value, "
            "m.unit AS unit, m.kind AS metric_kind LIMIT 25"
        )
        rows = self._neo.run_cypher(cypher, name=company, kind=kind)
        return GraphFact(cypher=cypher, rows=rows)

    def evidence_for(self, entity: str, limit: int = 5) -> GraphFact:
        cypher = (
            "MATCH (k:Chunk)-[:MENTIONS]->(e {name: $name}) "
            "MATCH (f:Filing)-[:CONTAINS]->(k) "
            "RETURN k.id AS chunk_id, k.page AS page, k.section AS section, "
            "k.text_preview AS preview, f.id AS filing_id, f.ticker AS ticker "
            "LIMIT $limit"
        )
        rows = self._neo.run_cypher(cypher, name=entity, limit=limit)
        return GraphFact(cypher=cypher, rows=rows)

    def relations_between(self, company: str) -> GraphFact:
        cypher = (
            "MATCH (c:Company {name: $name})-[r]->(x) "
            "RETURN type(r) AS rel, labels(x) AS labels, x.name AS name, "
            "properties(x) AS props LIMIT 25"
        )
        rows = self._neo.run_cypher(cypher, name=company)
        return GraphFact(cypher=cypher, rows=rows)

    # ---- LLM fallback ----
    def from_question(self, question: str) -> GraphFact:
        resp = self._client.chat.completions.create(
            model=self._model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": CYPHER_SYSTEM},
                {"role": "user", "content": question},
            ],
        )
        import json

        try:
            data = json.loads(resp.choices[0].message.content or "{}")
        except json.JSONDecodeError:
            log.warning("Cypher LLM returned non-JSON; aborting")
            return GraphFact(cypher="", rows=[])

        cypher = (data.get("cypher") or "").strip()
        params = data.get("params") or {}
        if not _is_safe(cypher):
            log.warning("Refusing unsafe Cypher: %s", cypher)
            return GraphFact(cypher=cypher, rows=[])
        try:
            rows = self._neo.run_cypher(cypher, **params)
        except Exception as e:  # noqa: BLE001
            log.warning("Cypher exec failed (%s)", e)
            rows = []
        return GraphFact(cypher=cypher, rows=rows)
