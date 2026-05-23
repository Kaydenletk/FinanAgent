"""Unit tests for the deterministic audit node.

No external services. We construct a synthetic state and call audit_node.
"""
from __future__ import annotations

from finagent.agents.nodes import audit_node
from finagent.agents.state import AgentState, Claim


def _state(
    claims: list[Claim],
    graph_facts: list[dict],
    chunk_ids: list[str],
    iteration: int = 1,
) -> AgentState:
    return {
        "question": "test",
        "claims": claims,
        "graph_facts": graph_facts,
        "vector_chunks": [{"chunk_id": c, "text": "x"} for c in chunk_ids],
        "iteration": iteration,
        "trace": [],
    }


def test_verified_when_numeric_matches_graph() -> None:
    claims = [
        Claim(
            text="Apple holds a $50B long-term debt",
            metric_value=50_000_000_000,
            metric_unit="USD",
            entity="Apple Inc.",
            citation_chunk_ids=["chunk-a"],
        )
    ]
    facts = [
        {"kind": "metric", "metric": "long_term_debt", "value": 50_000_000_000, "unit": "USD"}
    ]
    state = _state(claims, facts, ["chunk-a"])
    out = audit_node(state)
    audit = out["audit"]
    assert audit.findings[0].status == "verified"
    assert audit.hallucination_score == 0.0


def test_discrepancy_when_numeric_mismatches() -> None:
    claims = [
        Claim(
            text="Apple holds a $50M long-term debt",  # wrong order of magnitude
            metric_value=50_000_000,
            metric_unit="USD",
            citation_chunk_ids=["chunk-a"],
        )
    ]
    facts = [
        {"kind": "metric", "metric": "long_term_debt", "value": 50_000_000_000, "unit": "USD"}
    ]
    state = _state(claims, facts, ["chunk-a"])
    out = audit_node(state)
    audit = out["audit"]
    assert audit.findings[0].status == "discrepancy"
    assert audit.hallucination_score == 1.0
    assert audit.needs_correction


def test_unsupported_when_citation_missing() -> None:
    claims = [
        Claim(text="claim", citation_chunk_ids=["does-not-exist"])
    ]
    state = _state(claims, [], ["chunk-a"])
    out = audit_node(state)
    assert out["audit"].findings[0].status == "unsupported"


def test_no_correction_after_max_iterations() -> None:
    """Even if discrepancy, after MAX_ITERATIONS we stop looping."""
    claims = [
        Claim(text="x", metric_value=1, citation_chunk_ids=["chunk-a"])
    ]
    facts = [{"kind": "metric", "metric": "m", "value": 999, "unit": "USD"}]
    state = _state(claims, facts, ["chunk-a"], iteration=2)
    out = audit_node(state)
    assert out["audit"].findings[0].status == "discrepancy"
    assert out["audit"].needs_correction is False
