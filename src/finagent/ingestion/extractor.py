"""LLM-driven extractor: chunk → ExtractionResult (entities + relations).

Uses OpenAI structured-output mode (response_format=pydantic).
"""
from __future__ import annotations

import json

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from finagent.config import get_settings
from finagent.ingestion.parser import Chunk
from finagent.logging_setup import get_logger
from finagent.storage.schema import ExtractionResult, NodeLabel, RelType

log = get_logger(__name__)


EXTRACTION_SYSTEM = """You extract financial entities and relationships from SEC 10-K text.

OUTPUT RULES:
- Only emit facts explicitly grounded in the input text. Never infer beyond it.
- Normalize entity names: "Apple Inc.", "Goldman Sachs Group, Inc.".
- Metric nodes MUST include properties: value (number), unit (e.g. USD), kind
  (one of: revenue, net_income, liability, asset, expense, eps, ratio).
- Use ISO date strings for dates.
- Prefer relation types from this list:
  HAS_LIABILITY, HAS_REVENUE, HAS_ASSET, HAS_EXPENSE,
  EMPLOYS, MANAGES, AUDITED_BY, EXPOSED_TO, REPORTED_ON, OPERATES_IN.
- Skip boilerplate, footers, table-of-contents lines.

Return STRICT JSON conforming to the provided schema. No commentary.
"""


# Sections worth running the extractor on (cheap filter)
EXTRACTABLE_SECTIONS = {
    "BUSINESS",
    "RISK_FACTORS",
    "MD_AND_A",
    "QUANT_QUAL_MARKET_RISK",
    "FINANCIAL_STATEMENTS",
    "DIRECTORS_AND_OFFICERS",
    "EXECUTIVE_COMPENSATION",
    "ACCOUNTANT_FEES",
    "LEGAL_PROCEEDINGS",
}


class EntityExtractor:
    def __init__(self) -> None:
        s = get_settings()
        self._client = OpenAI(api_key=s.openai_api_key)
        self._model = s.openai_model

    def should_extract(self, chunk: Chunk) -> bool:
        return chunk.section in EXTRACTABLE_SECTIONS

    @retry(wait=wait_exponential(min=1, max=20), stop=stop_after_attempt(3), reraise=True)
    def extract(self, chunk: Chunk) -> ExtractionResult:
        prompt = self._build_prompt(chunk)
        resp = self._client.chat.completions.create(
            model=self._model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM},
                {"role": "user", "content": prompt},
            ],
        )
        raw = resp.choices[0].message.content or "{}"
        try:
            parsed = ExtractionResult.model_validate_json(raw)
        except Exception as e:
            log.warning("Extractor JSON parse failure (%s) — returning empty", e)
            return ExtractionResult()

        # Stamp evidence on every relation
        for rel in parsed.relations:
            if not rel.evidence_chunk_id:
                rel.evidence_chunk_id = chunk.chunk_id
        return parsed

    def _build_prompt(self, chunk: Chunk) -> str:
        schema_hint = {
            "entities": [
                {
                    "name": "string",
                    "label": [lbl.value for lbl in NodeLabel],
                    "aliases": ["string"],
                    "properties": {"key": "scalar"},
                }
            ],
            "relations": [
                {
                    "source": "string",
                    "source_label": [lbl.value for lbl in NodeLabel],
                    "target": "string",
                    "target_label": [lbl.value for lbl in NodeLabel],
                    "rel_type": [r.value for r in RelType],
                    "properties": {"key": "scalar"},
                }
            ],
        }
        return (
            f"FILING: {chunk.filing_id}\n"
            f"TICKER: {chunk.ticker}\n"
            f"SECTION: {chunk.section}\n"
            f"PAGE: {chunk.page}\n\n"
            f"TEXT:\n{chunk.text}\n\n"
            f"SCHEMA (for shape only):\n{json.dumps(schema_hint, indent=2)}"
        )
