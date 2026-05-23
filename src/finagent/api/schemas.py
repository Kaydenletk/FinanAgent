"""Wire-format models for the HTTP API.

These are decoupled from internal AgentState so the frontend has a stable
contract while internals can evolve.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    ticker: str | None = Field(default=None, max_length=8)


class VectorChunk(BaseModel):
    chunk_id: str
    filing_id: str
    ticker: str
    page: int
    section: str
    text: str
    score: float


class GraphFact(BaseModel):
    kind: str            # "metric" | "relation" | "freeform"
    rel: str | None = None
    metric: str | None = None
    value: float | str | None = None
    unit: str | None = None
    metric_kind: str | None = None
    name: str | None = None
    labels: list[str] | None = None


class ClaimDTO(BaseModel):
    text: str
    metric_value: float | None = None
    metric_unit: str | None = None
    entity: str | None = None
    citation_chunk_ids: list[str] = Field(default_factory=list)


class FindingDTO(BaseModel):
    claim: ClaimDTO
    status: str          # "verified" | "discrepancy" | "unsupported"
    note: str = ""


class AuditDTO(BaseModel):
    findings: list[FindingDTO]
    hallucination_score: float
    context_precision: float
    needs_correction: bool


class AskResponse(BaseModel):
    question: str
    ticker: str | None
    answer: str
    audit: AuditDTO | None
    vector_chunks: list[VectorChunk]
    graph_facts: list[GraphFact]
    cypher_used: list[str]
    trace: list[str]
    iterations: int


class HealthResponse(BaseModel):
    status: str          # "ok" | "degraded"
    neo4j: str           # "ok" | "down"
    qdrant: str
    model: str
    tickers: list[str]


class BenchmarkSummary(BaseModel):
    run_id: str
    name: str            # "financebench"
    n_items: int
    numeric_accuracy: float
    exact_accuracy: float
    audit_verified_rate: float
    mean_hallucination_score: float
    mean_iterations: float
    baseline_label: str  # e.g. "GPT-4 reported ~19%"
    baseline_accuracy: float
