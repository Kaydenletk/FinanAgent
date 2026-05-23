"""FastAPI service.

Run:
    uvicorn finagent.api.main:app --reload --port 8000
"""
from __future__ import annotations

import glob
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from finagent.agents.graph import run as run_agent
from finagent.api.schemas import (
    AskRequest,
    AskResponse,
    AuditDTO,
    BenchmarkSummary,
    ClaimDTO,
    FindingDTO,
    GraphFact,
    HealthResponse,
    VectorChunk,
)
from finagent.config import get_settings
from finagent.logging_setup import get_logger
from finagent.storage.neo4j_client import Neo4jClient
from finagent.storage.qdrant_client import QdrantStore

log = get_logger(__name__)
settings = get_settings()

app = FastAPI(title="FinAgent API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- #
# Health                                                                       #
# --------------------------------------------------------------------------- #
@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    neo_ok = qdr_ok = False
    try:
        Neo4jClient().run_cypher("RETURN 1 AS ok")
        neo_ok = True
    except Exception as e:  # noqa: BLE001
        log.warning("Neo4j health check failed: %s", e)
    try:
        QdrantStore().ensure_collection()
        qdr_ok = True
    except Exception as e:  # noqa: BLE001
        log.warning("Qdrant health check failed: %s", e)
    status = "ok" if (neo_ok and qdr_ok) else "degraded"
    return HealthResponse(
        status=status,
        neo4j="ok" if neo_ok else "down",
        qdrant="ok" if qdr_ok else "down",
        model=settings.openai_model,
        tickers=settings.ticker_list,
    )


@app.get("/api/tickers")
def tickers() -> dict[str, list[str]]:
    return {"tickers": settings.ticker_list}


# Resume-trophy KPI: surface the most recent FinanceBench run so the dashboard
# can render a "FinanceBench 70% vs GPT-4 19%" badge. Returns 404 if no runs
# have been written yet.
@app.get("/api/benchmarks/financebench", response_model=BenchmarkSummary)
def latest_financebench() -> BenchmarkSummary:
    eval_dir = Path("eval_runs")
    runs = sorted(glob.glob(str(eval_dir / "finbench-*.json")))
    if not runs:
        raise HTTPException(status_code=404, detail="no FinanceBench runs found")
    data = json.loads(Path(runs[-1]).read_text())
    return BenchmarkSummary(
        run_id=data["run_id"],
        name="financebench",
        n_items=data["n_items"],
        numeric_accuracy=data["numeric_accuracy"],
        exact_accuracy=data["exact_accuracy"],
        audit_verified_rate=data["audit_verified_rate"],
        mean_hallucination_score=data["mean_hallucination_score"],
        mean_iterations=data["mean_iterations"],
        baseline_label="GPT-4 (Patronus 2023, full benchmark)",
        baseline_accuracy=0.19,
    )


# --------------------------------------------------------------------------- #
# Ask                                                                          #
# --------------------------------------------------------------------------- #
@app.post("/api/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    try:
        state = run_agent(req.question, ticker=req.ticker)
    except Exception as e:  # noqa: BLE001
        log.exception("Agent run failed")
        raise HTTPException(status_code=500, detail=f"agent_error: {e}") from e

    audit = _map_audit(state.get("audit"))
    return AskResponse(
        question=req.question,
        ticker=state.get("ticker"),
        answer=state.get("final_answer", ""),
        audit=audit,
        vector_chunks=[_map_chunk(c) for c in state.get("vector_chunks", [])],
        graph_facts=[_map_fact(f) for f in state.get("graph_facts", [])],
        cypher_used=state.get("cypher_used", []),
        trace=state.get("trace", []),
        iterations=state.get("iteration", 0),
    )


def _map_chunk(c: dict[str, Any]) -> VectorChunk:
    return VectorChunk(
        chunk_id=c["chunk_id"],
        filing_id=c["filing_id"],
        ticker=c["ticker"],
        page=int(c["page"]),
        section=c["section"],
        text=c["text"],
        score=float(c.get("score", 0.0)),
    )


def _map_fact(f: dict[str, Any]) -> GraphFact:
    value = f.get("value")
    if value is not None and not isinstance(value, (int, float, str)):
        value = str(value)
    return GraphFact(
        kind=f.get("kind", "freeform"),
        rel=f.get("rel"),
        metric=f.get("metric"),
        value=value,
        unit=f.get("unit"),
        metric_kind=f.get("metric_kind"),
        name=f.get("name"),
        labels=f.get("labels"),
    )


def _map_audit(audit: Any) -> AuditDTO | None:
    if audit is None:
        return None
    return AuditDTO(
        findings=[
            FindingDTO(
                claim=ClaimDTO(**f.claim.model_dump()),
                status=f.status,
                note=f.note,
            )
            for f in audit.findings
        ],
        hallucination_score=audit.hallucination_score,
        context_precision=audit.context_precision,
        needs_correction=audit.needs_correction,
    )
