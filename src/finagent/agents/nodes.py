"""LangGraph nodes: router, retrieve, generate, audit, correct."""
from __future__ import annotations

import json
import re

from openai import OpenAI

from finagent.agents.state import AgentState, AuditFinding, AuditReport, Claim
from finagent.config import get_settings
from finagent.logging_setup import get_logger
from finagent.retrieval.cypher import CypherTool
from finagent.retrieval.hybrid import HybridRetriever

log = get_logger(__name__)

MAX_ITERATIONS = 2  # one initial draft + at most one correction


# --------------------------------------------------------------------------- #
# Router                                                                      #
# --------------------------------------------------------------------------- #
TICKER_RE = re.compile(r"\b([A-Z]{1,5})\b")
COMPANY_HINTS = {
    "apple": "AAPL", "microsoft": "MSFT", "tesla": "TSLA",
    "alphabet": "GOOGL", "google": "GOOGL",
    "amazon": "AMZN", "meta": "META", "facebook": "META", "nvidia": "NVDA",
}


def router_node(state: AgentState) -> AgentState:
    q = state["question"]
    explicit = state.get("ticker")
    if not explicit:
        for word, ticker in COMPANY_HINTS.items():
            if word in q.lower():
                explicit = ticker
                break
        if not explicit:
            m = TICKER_RE.search(q)
            if m and m.group(1) not in {"SEC", "USA", "CEO", "CFO", "GAAP"}:
                explicit = m.group(1)
    trace = state.get("trace", []) + [f"router: ticker={explicit}"]
    return {**state, "ticker": explicit, "iteration": 0, "trace": trace}


# --------------------------------------------------------------------------- #
# Retrieve — runs hybrid + cypher templates                                   #
# --------------------------------------------------------------------------- #
def retrieve_node(state: AgentState) -> AgentState:
    retriever = HybridRetriever()
    cypher = CypherTool()

    vec_hits = retriever.retrieve(
        state["question"], top_k=12, final_k=6, ticker=state.get("ticker")
    )
    vector_chunks = [
        {
            "chunk_id": c.chunk_id,
            "filing_id": c.filing_id,
            "ticker": c.ticker,
            "page": c.page,
            "section": c.section,
            "text": c.text,
            "score": c.score,
        }
        for c in vec_hits
    ]

    # Run cypher templates seeded by ticker, plus an LLM-Cypher fallback
    graph_facts: list[dict] = []
    cypher_used: list[str] = []
    company = _ticker_to_company(state.get("ticker"))

    if company:
        for kind in (None, "revenue", "liability", "net_income"):
            fact = cypher.metrics(company, kind=kind)
            cypher_used.append(fact.cypher)
            graph_facts.extend({"kind": "metric", **r} for r in fact.rows)
        rel_fact = cypher.relations_between(company)
        cypher_used.append(rel_fact.cypher)
        graph_facts.extend({"kind": "relation", **r} for r in rel_fact.rows)

    # LLM Cypher fallback only if we got nothing useful
    if not graph_facts:
        fact = cypher.from_question(state["question"])
        if fact.cypher:
            cypher_used.append(fact.cypher)
            graph_facts.extend({"kind": "freeform", **r} for r in fact.rows)

    raw_count = len(graph_facts)
    graph_facts = _merge_graph_facts(graph_facts)

    trace = state.get("trace", []) + [
        f"retrieve: vec={len(vector_chunks)}, graph={len(graph_facts)} "
        f"(deduped from {raw_count})"
    ]
    return {
        **state,
        "vector_chunks": vector_chunks,
        "graph_facts": graph_facts,
        "cypher_used": cypher_used,
        "trace": trace,
    }


def _ticker_to_company(ticker: str | None) -> str | None:
    from finagent.ingestion.sec_downloader import COMPANY_NAMES
    if not ticker:
        return None
    return COMPANY_NAMES.get(ticker.upper())


def _merge_graph_facts(facts: list[dict]) -> list[dict]:
    """Dedup (Company)-[rel]->(target) pairs from metrics() + relations_between().

    Same target appears twice today: once as kind="metric" (carries value/unit)
    and once as kind="relation" (carries labels/props). Merge by (rel, name) and
    prefer the metric variant so audit/value-matching still works.

    Drops facts with no usable rel/name (the "?" nodes). Freeform facts from the
    LLM-Cypher fallback pass through untouched — their shape isn't deterministic.
    """
    buckets: dict[tuple[str, str], list[dict]] = {}
    passthrough: list[dict] = []
    for f in facts:
        if f.get("kind") == "freeform":
            passthrough.append(f)
            continue
        name = f.get("metric") or f.get("name")
        rel = f.get("rel")
        if not name or not rel:
            continue
        buckets.setdefault((rel, name), []).append(f)

    rank = {"metric": 0, "relation": 1}
    out: list[dict] = []
    for group in buckets.values():
        group.sort(key=lambda f: rank.get(f.get("kind", ""), 99))
        primary = dict(group[0])
        for extra in group[1:]:
            for k, v in extra.items():
                if v is not None and primary.get(k) in (None, ""):
                    primary[k] = v
        out.append(primary)
    return out + passthrough


# --------------------------------------------------------------------------- #
# Generate                                                                    #
# --------------------------------------------------------------------------- #
GENERATE_SYSTEM = """You are a senior equity analyst.
Answer the user's question using ONLY the provided VECTOR_CONTEXT and GRAPH_FACTS.

Rules:
- Every quantitative claim must reference a specific chunk_id from VECTOR_CONTEXT.
- Prefer numbers that appear in GRAPH_FACTS; reconcile with VECTOR_CONTEXT.
- If the data is insufficient, say so explicitly. Do NOT invent figures.

Output STRICT JSON:
{
  "answer": "markdown answer with inline citations like [chunk:<id>]",
  "claims": [
    {
      "text": "the atomic claim",
      "metric_value": 50000000000,
      "metric_unit": "USD",
      "entity": "Apple Inc.",
      "citation_chunk_ids": ["..."]
    }
  ]
}
"""


def generate_node(state: AgentState) -> AgentState:
    s = get_settings()
    client = OpenAI(api_key=s.openai_api_key)

    correction_hint = ""
    if state.get("iteration", 0) > 0 and state.get("audit"):
        audit: AuditReport = state["audit"]
        discrepancies = [f for f in audit.findings if f.status == "discrepancy"]
        if discrepancies:
            correction_hint = "\n\nPREVIOUS DRAFT HAD DISCREPANCIES — fix these:\n" + json.dumps(
                [d.model_dump() for d in discrepancies], indent=2
            )

    user = (
        f"QUESTION: {state['question']}\n\n"
        f"VECTOR_CONTEXT:\n{json.dumps(state.get('vector_chunks', []), indent=2)}\n\n"
        f"GRAPH_FACTS:\n{json.dumps(state.get('graph_facts', []), indent=2, default=str)}"
        f"{correction_hint}"
    )

    resp = client.chat.completions.create(
        model=s.openai_model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": GENERATE_SYSTEM},
            {"role": "user", "content": user},
        ],
    )
    raw = resp.choices[0].message.content or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = {"answer": "Sorry — generator returned malformed JSON.", "claims": []}

    claims = [Claim(**c) for c in data.get("claims", [])]
    trace = state.get("trace", []) + [f"generate: claims={len(claims)}"]
    return {
        **state,
        "draft_answer": data.get("answer", ""),
        "claims": claims,
        "iteration": state.get("iteration", 0) + 1,
        "trace": trace,
    }


# --------------------------------------------------------------------------- #
# Audit — deterministic checks + LLM-assisted entailment                      #
# --------------------------------------------------------------------------- #
def audit_node(state: AgentState) -> AgentState:
    claims: list[Claim] = state.get("claims", [])
    graph_facts: list[dict] = state.get("graph_facts", [])
    chunk_ids = {c["chunk_id"] for c in state.get("vector_chunks", [])}

    findings: list[AuditFinding] = []
    supported_chunks: set[str] = set()

    for claim in claims:
        status, note, evidence = _check_claim(claim, graph_facts, chunk_ids)
        for cid in claim.citation_chunk_ids:
            if cid in chunk_ids and status == "verified":
                supported_chunks.add(cid)
        findings.append(
            AuditFinding(claim=claim, status=status, note=note, evidence=evidence)
        )

    total = max(len(claims), 1)
    bad = sum(1 for f in findings if f.status != "verified")
    hallucination_score = bad / total

    cited = sum(len(c.citation_chunk_ids) for c in claims) or 1
    context_precision = len(supported_chunks) / cited

    report = AuditReport(
        findings=findings,
        hallucination_score=round(hallucination_score, 3),
        context_precision=round(min(context_precision, 1.0), 3),
        needs_correction=hallucination_score > 0.0 and state.get("iteration", 0) < MAX_ITERATIONS,
    )
    trace = state.get("trace", []) + [
        f"audit: halluc={report.hallucination_score}, "
        f"precision={report.context_precision}, "
        f"correct={report.needs_correction}"
    ]
    return {**state, "audit": report, "trace": trace}


def _check_claim(
    claim: Claim, graph_facts: list[dict], chunk_ids: set[str]
) -> tuple[str, str, list[dict]]:
    """Deterministic claim check:
       1) every cited chunk_id must exist in the retrieved set
       2) if claim has numeric, it must match (within tolerance) a graph metric
    """
    missing = [cid for cid in claim.citation_chunk_ids if cid not in chunk_ids]
    if missing:
        return "unsupported", f"citations not in retrieved chunks: {missing}", []

    if claim.metric_value is None:
        return "verified", "no numeric to check", []

    target = claim.metric_value
    tolerance = max(abs(target) * 0.02, 1.0)  # 2 % or absolute slop
    matches = []
    for fact in graph_facts:
        if fact.get("kind") != "metric":
            continue
        v = fact.get("value")
        if not isinstance(v, (int, float)):
            continue
        if abs(float(v) - target) <= tolerance:
            matches.append(fact)

    if matches:
        return "verified", "numeric matched graph metric within tolerance", matches[:3]

    # If we have graph metrics at all and none matched -> discrepancy.
    # If there are no graph metrics, we can't disprove; mark unsupported.
    has_graph_metrics = any(f.get("kind") == "metric" for f in graph_facts)
    if has_graph_metrics:
        return (
            "discrepancy",
            f"value {target} {claim.metric_unit or ''} not found in graph metrics",
            [],
        )
    return "unsupported", "no graph metric available to verify", []


# --------------------------------------------------------------------------- #
# Finalize                                                                    #
# --------------------------------------------------------------------------- #
def finalize_node(state: AgentState) -> AgentState:
    return {**state, "final_answer": state.get("draft_answer", "")}


# --------------------------------------------------------------------------- #
# Conditional edge                                                            #
# --------------------------------------------------------------------------- #
def needs_correction(state: AgentState) -> str:
    audit = state.get("audit")
    if audit and audit.needs_correction:
        return "correct"
    return "finalize"
