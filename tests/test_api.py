"""HTTP smoke tests for the FastAPI service.

Uses TestClient + the same fake agent harness as test_agent_e2e.py.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client():
    from finagent.api.main import app
    return TestClient(app)


@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_ask_endpoint_returns_audited_response(
    client,
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a", ticker="AAPL")
    seed_metrics(rows=[factories["metric_row"]("long_term_debt", 50_000_000_000)])

    Claim = factories["Claim"]
    enqueue_generator(
        (
            "Apple has **$50B** in long-term debt.",
            [Claim(text="Apple holds $50B long-term debt.",
                   metric_value=50_000_000_000, metric_unit="USD",
                   citation_chunk_ids=["chunk-a"])],
        )
    )

    resp = client.post("/api/ask",
                       json={"question": "Apple debt?", "ticker": "AAPL"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["question"] == "Apple debt?"
    assert body["ticker"] == "AAPL"
    assert body["iterations"] == 1
    assert body["audit"]["hallucination_score"] == 0.0
    assert body["audit"]["findings"][0]["status"] == "verified"
    assert "$50B" in body["answer"]


@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_ask_endpoint_self_correction(
    client,
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a", ticker="AAPL")
    seed_metrics(rows=[factories["metric_row"]("long_term_debt", 50_000_000_000)])
    Claim = factories["Claim"]
    enqueue_generator(
        ("$50M wrong",  [Claim(text="$50M", metric_value=50_000_000,
                               metric_unit="USD", citation_chunk_ids=["chunk-a"])]),
        ("$50B fixed", [Claim(text="$50B", metric_value=50_000_000_000,
                              metric_unit="USD", citation_chunk_ids=["chunk-a"])]),
    )
    resp = client.post("/api/ask", json={"question": "Apple debt", "ticker": "AAPL"})
    body = resp.json()
    assert body["iterations"] == 2
    assert body["audit"]["findings"][0]["status"] == "verified"


def test_ask_validates_input(client):
    resp = client.post("/api/ask", json={"question": ""})
    assert resp.status_code == 422


def test_health_endpoint_responds(client):
    """Health route returns 200 even when Neo4j/Qdrant unreachable (degraded status)."""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "status" in body and "neo4j" in body and "qdrant" in body
    assert body["model"]
    assert isinstance(body["tickers"], list)
