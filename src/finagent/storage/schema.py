"""Graph schema — node labels, relationship types, Pydantic models for facts."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

# ---- Node labels ----

class NodeLabel(str, Enum):
    COMPANY = "Company"
    FILING = "Filing"
    SECTION = "Section"
    CHUNK = "Chunk"
    METRIC = "Metric"           # $ amounts, percentages, ratios
    PERSON = "Person"           # executives, board
    INSTITUTION = "Institution" # banks, auditors, regulators
    PRODUCT = "Product"
    RISK = "Risk"
    DATE = "Date"


# ---- Relationship types ----

class RelType(str, Enum):
    FILED = "FILED"                       # Company -> Filing
    CONTAINS = "CONTAINS"                 # Filing -> Section / Section -> Chunk
    MENTIONS = "MENTIONS"                 # Chunk -> (Metric/Person/...)
    HAS_LIABILITY = "HAS_LIABILITY"       # Company -> Metric (with kind=liability)
    HAS_REVENUE = "HAS_REVENUE"
    HAS_ASSET = "HAS_ASSET"
    HAS_EXPENSE = "HAS_EXPENSE"
    EMPLOYS = "EMPLOYS"                   # Company -> Person
    MANAGES = "MANAGES"                   # Institution -> Metric
    AUDITED_BY = "AUDITED_BY"             # Company -> Institution
    EXPOSED_TO = "EXPOSED_TO"             # Company -> Risk
    REPORTED_ON = "REPORTED_ON"           # Filing -> Date
    OPERATES_IN = "OPERATES_IN"           # Company -> (region/segment as Product)


# ---- Pydantic models for LLM-extracted facts ----

class ExtractedEntity(BaseModel):
    name: str = Field(..., description="Canonical entity name, e.g. 'Apple Inc.'")
    label: NodeLabel
    aliases: list[str] = Field(default_factory=list)
    properties: dict[str, str | float | int | bool] = Field(default_factory=dict)


class ExtractedRelation(BaseModel):
    source: str = Field(..., description="Source entity canonical name")
    source_label: NodeLabel
    target: str = Field(..., description="Target entity canonical name")
    target_label: NodeLabel
    rel_type: RelType
    properties: dict[str, str | float | int | bool] = Field(default_factory=dict)
    evidence_chunk_id: str | None = Field(
        default=None, description="Chunk ID from which this relation was extracted"
    )


class ExtractionResult(BaseModel):
    """LLM output schema for one chunk."""
    entities: list[ExtractedEntity] = Field(default_factory=list)
    relations: list[ExtractedRelation] = Field(default_factory=list)


# ---- Cypher: schema setup ----

CONSTRAINTS = [
    "CREATE CONSTRAINT company_name IF NOT EXISTS FOR (c:Company) REQUIRE c.name IS UNIQUE",
    "CREATE CONSTRAINT filing_id IF NOT EXISTS FOR (f:Filing) REQUIRE f.id IS UNIQUE",
    "CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (k:Chunk) REQUIRE k.id IS UNIQUE",
    "CREATE CONSTRAINT person_name IF NOT EXISTS FOR (p:Person) REQUIRE p.name IS UNIQUE",
    "CREATE CONSTRAINT institution_name IF NOT EXISTS FOR (i:Institution) REQUIRE i.name IS UNIQUE",
    "CREATE INDEX metric_value IF NOT EXISTS FOR (m:Metric) ON (m.value)",
    "CREATE INDEX chunk_page IF NOT EXISTS FOR (k:Chunk) ON (k.page)",
]
