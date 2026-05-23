"""In-memory fakes for end-to-end agent tests.

No network, no Docker. The fakes mimic only the surface the agent code touches:
  * `FakeOpenAI`              - drop-in for `openai.OpenAI` (chat.completions + embeddings)
  * `FakeRetriever`           - drop-in for `HybridRetriever`
  * `FakeCypherTool`          - drop-in for `CypherTool`
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from finagent.retrieval.cypher import GraphFact
from finagent.retrieval.hybrid import RetrievedChunk


# --------------------------------------------------------------------------- #
# OpenAI                                                                      #
# --------------------------------------------------------------------------- #
def _det_vec(text: str, dims: int = 16) -> list[float]:
    """Deterministic unit vector from text hash — sufficient for fake retrieval."""
    h = abs(hash(text))
    raw = [((h >> (i * 4)) & 0xFF) / 255.0 for i in range(dims)]
    norm = math.sqrt(sum(x * x for x in raw)) or 1.0
    return [x / norm for x in raw]


@dataclass
class _Message:
    content: str


@dataclass
class _Choice:
    message: _Message


@dataclass
class _ChatResponse:
    choices: list[_Choice]


@dataclass
class _EmbeddingItem:
    embedding: list[float]


@dataclass
class _EmbeddingResponse:
    data: list[_EmbeddingItem]


class _FakeChatCompletions:
    def __init__(self, queue: deque[str]) -> None:
        self._queue = queue
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> _ChatResponse:
        self.calls.append(kwargs)
        content = self._queue.popleft() if self._queue else "{}"
        return _ChatResponse(choices=[_Choice(message=_Message(content=content))])


class _FakeEmbeddings:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(self, model: str, input: list[str]) -> _EmbeddingResponse:
        self.calls.append({"model": model, "n": len(input)})
        return _EmbeddingResponse(
            data=[_EmbeddingItem(embedding=_det_vec(t)) for t in input]
        )


class _Chat:
    def __init__(self, completions: _FakeChatCompletions) -> None:
        self.completions = completions


class FakeOpenAI:
    """Singleton-friendly fake of the openai.OpenAI client.

    Each test enqueues the chat responses it expects. The agent's `OpenAI(...)`
    constructor is monkey-patched to return the same shared instance, so
    queued responses survive across the (router/generate/correct) calls.
    """

    def __init__(self) -> None:
        self._queue: deque[str] = deque()
        self.chat = _Chat(_FakeChatCompletions(self._queue))
        self.embeddings = _FakeEmbeddings()

    def queue(self, *responses: str) -> None:
        for r in responses:
            self._queue.append(r)

    @property
    def chat_calls(self) -> list[dict[str, Any]]:
        return self.chat.completions.calls

    @property
    def embedding_calls(self) -> list[dict[str, Any]]:
        return self.embeddings.calls


# --------------------------------------------------------------------------- #
# Retriever                                                                   #
# --------------------------------------------------------------------------- #
@dataclass
class FakeRetriever:
    """Drop-in replacement for HybridRetriever. Returns canned RetrievedChunks."""
    canned: list[RetrievedChunk] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 12,
        final_k: int = 6,
        ticker: str | None = None,
    ) -> list[RetrievedChunk]:
        self.calls.append({"query": query, "top_k": top_k, "final_k": final_k, "ticker": ticker})
        return list(self.canned[:final_k])


def make_chunk(
    chunk_id: str,
    *,
    ticker: str = "AAPL",
    page: int = 1,
    section: str = "MD_AND_A",
    text: str = "stub",
    score: float = 0.9,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        filing_id=f"{ticker}-10-K-fake",
        ticker=ticker,
        page=page,
        section=section,
        text=text,
        score=score,
        source="fused",
    )


# --------------------------------------------------------------------------- #
# Cypher tool                                                                 #
# --------------------------------------------------------------------------- #
@dataclass
class FakeCypherTool:
    """Drop-in replacement for CypherTool. Returns canned GraphFacts."""
    metric_rows: list[dict[str, Any]] = field(default_factory=list)
    relation_rows: list[dict[str, Any]] = field(default_factory=list)
    freeform_rows: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def metrics(self, company: str, kind: str | None = None) -> GraphFact:
        self.calls.append({"op": "metrics", "company": company, "kind": kind})
        if kind is None:
            return GraphFact(cypher="MATCH (c:Company)-[]->(m:Metric) RETURN m",
                             rows=list(self.metric_rows))
        return GraphFact(
            cypher=f"MATCH (c:Company)-[]->(m:Metric {{kind:'{kind}'}})",
            rows=[r for r in self.metric_rows if r.get("kind") == kind],
        )

    def relations_between(self, company: str) -> GraphFact:
        self.calls.append({"op": "relations", "company": company})
        return GraphFact(cypher="MATCH (c:Company)-[r]->(x) RETURN r,x",
                         rows=list(self.relation_rows))

    def from_question(self, question: str) -> GraphFact:
        self.calls.append({"op": "freeform", "question": question})
        return GraphFact(cypher="MATCH (n) RETURN n LIMIT 25" if self.freeform_rows else "",
                         rows=list(self.freeform_rows))

    def evidence_for(self, entity: str, limit: int = 5) -> GraphFact:
        self.calls.append({"op": "evidence", "entity": entity, "limit": limit})
        return GraphFact(cypher="MATCH (k:Chunk)-[:MENTIONS]->(e)", rows=[])


# --------------------------------------------------------------------------- #
# Convenience builders for test data                                          #
# --------------------------------------------------------------------------- #
def metric_row(
    metric: str,
    value: float,
    unit: str = "USD",
    metric_kind: str = "liability",
    rel: str = "HAS_LIABILITY",
) -> dict[str, Any]:
    """Row shape matches what retrieve_node produces after wrapping a Cypher result."""
    return {
        "kind": "metric",
        "metric": metric,
        "value": value,
        "unit": unit,
        "metric_kind": metric_kind,
        "rel": rel,
    }


def relation_row(name: str, rel: str, labels: list[str] | None = None) -> dict[str, Any]:
    return {
        "kind": "relation",
        "name": name,
        "rel": rel,
        "labels": labels or ["Institution"],
        "props": {},
    }
