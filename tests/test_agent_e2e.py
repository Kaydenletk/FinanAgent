"""End-to-end tests for the LangGraph agent.

Patches the network-bound pieces (`OpenAI`, `HybridRetriever`, `CypherTool`)
and drives the full state machine: router → retrieve → generate → audit →
(correct) → finalize.

Each test scripts:
  1. What the retriever returns (chunks).
  2. What the cypher tool returns (graph facts).
  3. What the generator says on each draft (claims + answer).

Then asserts the audit outcome and the resulting final answer.
"""
from __future__ import annotations

import pytest

from finagent.agents.graph import build_agent
from finagent.agents.state import AgentState, AuditReport


def _invoke(question: str, ticker: str | None = "AAPL") -> AgentState:
    agent = build_agent()
    initial: AgentState = {"question": question, "ticker": ticker, "trace": []}
    return agent.invoke(initial)


# --------------------------------------------------------------------------- #
# Happy path                                                                  #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_verified_path_no_correction(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a", "chunk-b", ticker="AAPL")
    seed_metrics(
        rows=[factories["metric_row"]("long_term_debt", 50_000_000_000)],
        relations=[factories["relation_row"]("Goldman Sachs", "MANAGES")],
    )

    Claim = factories["Claim"]
    enqueue_generator(
        (
            "Apple holds **$50B** in long-term debt [chunk:chunk-a].",
            [
                Claim(
                    text="Apple holds $50B long-term debt.",
                    metric_value=50_000_000_000,
                    metric_unit="USD",
                    entity="Apple Inc.",
                    citation_chunk_ids=["chunk-a"],
                )
            ],
        )
    )

    state = _invoke("What is Apple's long-term debt?")

    audit: AuditReport = state["audit"]
    assert audit.findings[0].status == "verified"
    assert audit.hallucination_score == 0.0
    assert audit.context_precision == 1.0
    assert state["iteration"] == 1, "no self-correction expected"
    assert "$50B" in state["final_answer"]


# --------------------------------------------------------------------------- #
# Self-correction loop                                                        #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_discrepancy_triggers_self_correction(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    """First draft says $50M (wrong); audit catches it; second draft fixes it."""
    seed_chunks("chunk-a", ticker="AAPL")
    seed_metrics(
        rows=[factories["metric_row"]("long_term_debt", 50_000_000_000)],
    )

    Claim = factories["Claim"]
    # 1st draft: wrong magnitude → discrepancy
    bad_claim = Claim(
        text="Apple holds $50M long-term debt.",
        metric_value=50_000_000,
        metric_unit="USD",
        citation_chunk_ids=["chunk-a"],
    )
    # 2nd draft: corrected to $50B → verified
    good_claim = Claim(
        text="Apple holds $50B long-term debt.",
        metric_value=50_000_000_000,
        metric_unit="USD",
        citation_chunk_ids=["chunk-a"],
    )
    enqueue_generator(
        ("Apple has $50M debt.", [bad_claim]),
        ("Apple has $50B debt (corrected).", [good_claim]),
    )

    state = _invoke("Apple debt?")

    assert state["iteration"] == 2, "expected one self-correction"
    audit: AuditReport = state["audit"]
    assert audit.findings[0].status == "verified"
    assert audit.hallucination_score == 0.0
    assert "$50B" in state["final_answer"]


# --------------------------------------------------------------------------- #
# Self-correction is bounded                                                  #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_max_iterations_caps_self_correction(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    """Generator keeps making the same mistake; agent must stop after MAX_ITERATIONS."""
    seed_chunks("chunk-a", ticker="AAPL")
    seed_metrics(
        rows=[factories["metric_row"]("long_term_debt", 50_000_000_000)],
    )

    Claim = factories["Claim"]
    bad = Claim(
        text="Apple holds $1 in long-term debt.",
        metric_value=1.0,
        metric_unit="USD",
        citation_chunk_ids=["chunk-a"],
    )
    enqueue_generator(
        ("Draft 1 wrong.", [bad]),
        ("Draft 2 still wrong.", [bad]),
        ("Draft 3 would also be wrong.", [bad]),  # should never be consumed
    )

    state = _invoke("Apple debt?")

    assert state["iteration"] == 2, "must stop at MAX_ITERATIONS=2"
    audit = state["audit"]
    assert audit.findings[0].status == "discrepancy"
    assert audit.needs_correction is False, "loop must not request more correction"


# --------------------------------------------------------------------------- #
# Unsupported claim — citation missing from retrieved set                     #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_unsupported_when_citation_not_in_retrieved(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a", ticker="AAPL")
    seed_metrics(rows=[])

    Claim = factories["Claim"]
    bad = Claim(
        text="Mystery claim.",
        metric_value=None,
        citation_chunk_ids=["chunk-Z"],   # not in retrieved set
    )
    # If the agent self-corrects, the second draft also makes an unsupported
    # claim. needs_correction should still be True after iter 1 because
    # hallucination > 0; we provide a second response so the run completes.
    enqueue_generator(
        ("Made up.", [bad]),
        ("Still made up.", [bad]),
    )

    state = _invoke("Tell me anything.")
    audit = state["audit"]
    assert audit.findings[0].status == "unsupported"
    # hallucination > 0 -> at least one re-attempt
    assert state["iteration"] >= 1


# --------------------------------------------------------------------------- #
# Verified-without-numeric (no metric to check) still passes                  #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_qualitative_claim_with_valid_citation_is_verified(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a", "chunk-b", ticker="AAPL")
    seed_metrics(rows=[])  # no metrics — qualitative

    Claim = factories["Claim"]
    qual = Claim(
        text="Apple's MD&A discusses supply chain risk.",
        metric_value=None,
        citation_chunk_ids=["chunk-a"],
    )
    enqueue_generator(("Apple discusses supply chain risk.", [qual]))

    state = _invoke("Apple risks?")
    audit = state["audit"]
    assert audit.findings[0].status == "verified"
    assert audit.hallucination_score == 0.0
    assert state["iteration"] == 1


# --------------------------------------------------------------------------- #
# Router behaviour: ticker inferred from prose                                #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai", "fake_retriever", "fake_cypher")
def test_router_infers_ticker_from_company_name(
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a")
    seed_metrics(rows=[])
    Claim = factories["Claim"]
    enqueue_generator(("ok", [Claim(text="trivial", citation_chunk_ids=["chunk-a"])]))

    agent = build_agent()
    state = agent.invoke({"question": "Tell me about Tesla operations.", "trace": []})
    assert state["ticker"] == "TSLA"


# --------------------------------------------------------------------------- #
# Generator-malformed-JSON degrades gracefully                                #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_retriever", "fake_cypher")
def test_malformed_generator_response_is_handled(
    fake_openai,
    seed_chunks,
    seed_metrics,
):
    seed_chunks("chunk-a")
    seed_metrics(rows=[])
    # Queue raw non-JSON; agent must not crash.
    fake_openai.queue("THIS IS NOT JSON")

    state = _invoke("Anything?")
    # No claims => audit yields no findings; nothing to correct.
    audit: AuditReport = state["audit"]
    assert audit.findings == []
    assert "final_answer" in state


# --------------------------------------------------------------------------- #
# Sanity: retriever + cypher actually got called                              #
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures("fake_openai")
def test_retriever_and_cypher_are_invoked(
    fake_retriever,
    fake_cypher,
    seed_chunks,
    seed_metrics,
    enqueue_generator,
    factories,
):
    seed_chunks("chunk-a")
    seed_metrics(rows=[factories["metric_row"]("m", 1)])
    Claim = factories["Claim"]
    enqueue_generator(("ok", [Claim(text="ok", citation_chunk_ids=["chunk-a"])]))

    _invoke("Apple revenue?", ticker="AAPL")

    assert fake_retriever.calls, "retriever was never called"
    assert fake_retriever.calls[0]["ticker"] == "AAPL"
    # CypherTool should at least be queried for templates when ticker resolves
    ops = {c["op"] for c in fake_cypher.calls}
    assert "metrics" in ops or "relations" in ops
