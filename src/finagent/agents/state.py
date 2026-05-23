"""Shared LangGraph state."""
from __future__ import annotations

from typing import Annotated, TypedDict

from pydantic import BaseModel, Field


class Claim(BaseModel):
    """One atomic factual assertion the generator made."""
    text: str
    metric_value: float | None = None
    metric_unit: str | None = None
    entity: str | None = None
    citation_chunk_ids: list[str] = Field(default_factory=list)


class AuditFinding(BaseModel):
    claim: Claim
    status: str  # "verified" | "discrepancy" | "unsupported"
    evidence: list[dict] = Field(default_factory=list)
    note: str = ""


class AuditReport(BaseModel):
    findings: list[AuditFinding] = Field(default_factory=list)
    hallucination_score: float = 0.0   # 0.0 = perfect, 1.0 = all wrong
    context_precision: float = 0.0     # share of cited chunks that supported a claim
    needs_correction: bool = False


class AgentState(TypedDict, total=False):
    # Inputs
    question: str
    ticker: str | None

    # Retrieval
    vector_chunks: list[dict]
    graph_facts: list[dict]
    cypher_used: list[str]

    # Generation
    draft_answer: str
    claims: list[Claim]
    citations: list[dict]

    # Audit
    audit: AuditReport
    iteration: int

    # Final
    final_answer: str
    error: str | None

    # Debug / trace (append-only list)
    trace: Annotated[list[str], "trace"]
