"""Shared pytest fixtures.

* Sets safe defaults for env vars so config loads cleanly without a real .env
* Provides a `fake_openai` singleton patched into every module that does
  `OpenAI(...)` so all chat / embeddings calls go through the fake
* Provides `fake_retriever` and `fake_cypher` patched into `finagent.agents.nodes`
  so the agent loop can run without Neo4j or Qdrant
* Exposes high-level helpers (`enqueue_generator`, `seed_chunks`, `seed_metrics`)
  that test cases use to script the agent's world
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest

# Set BEFORE importing any finagent module — pydantic-settings reads env at import time
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
os.environ.setdefault("NEO4J_PASSWORD", "test-pw")
os.environ.setdefault("QDRANT_URL", "http://localhost:6333")
os.environ.setdefault("TICKERS", "AAPL,MSFT,TSLA")
os.environ.setdefault("APP_LOG_LEVEL", "WARNING")

# Defer finagent imports until after env is set
from finagent.agents.state import Claim  # noqa: E402
from tests.fakes import (  # noqa: E402
    FakeCypherTool,
    FakeOpenAI,
    FakeRetriever,
    make_chunk,
    metric_row,
    relation_row,
)


@pytest.fixture()
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> FakeOpenAI:
    """Single FakeOpenAI shared by every constructor call in the run."""
    instance = FakeOpenAI()

    def _factory(*_args: Any, **_kwargs: Any) -> FakeOpenAI:
        return instance

    # Every module that does `from openai import OpenAI` then `OpenAI(...)`.
    for path in (
        "finagent.agents.nodes.OpenAI",
        "finagent.ingestion.embeddings.OpenAI",
        "finagent.ingestion.extractor.OpenAI",
        "finagent.retrieval.cypher.OpenAI",
    ):
        monkeypatch.setattr(path, _factory)
    return instance


@pytest.fixture()
def fake_retriever(monkeypatch: pytest.MonkeyPatch) -> FakeRetriever:
    inst = FakeRetriever()
    monkeypatch.setattr("finagent.agents.nodes.HybridRetriever", lambda: inst)
    return inst


@pytest.fixture()
def fake_cypher(monkeypatch: pytest.MonkeyPatch) -> FakeCypherTool:
    inst = FakeCypherTool()
    monkeypatch.setattr("finagent.agents.nodes.CypherTool", lambda: inst)
    return inst


# --------------------------------------------------------------------------- #
# High-level helpers                                                          #
# --------------------------------------------------------------------------- #
@pytest.fixture()
def seed_chunks(fake_retriever: FakeRetriever) -> Callable[..., None]:
    def _seed(*chunk_ids: str, ticker: str = "AAPL") -> None:
        fake_retriever.canned = [
            make_chunk(cid, ticker=ticker, text=f"text for {cid}", page=i + 1)
            for i, cid in enumerate(chunk_ids)
        ]
    return _seed


@pytest.fixture()
def seed_metrics(fake_cypher: FakeCypherTool) -> Callable[..., None]:
    def _seed(rows: list[dict[str, Any]] | None = None,
             relations: list[dict[str, Any]] | None = None) -> None:
        if rows is not None:
            fake_cypher.metric_rows = rows
        if relations is not None:
            fake_cypher.relation_rows = relations
    return _seed


@pytest.fixture()
def enqueue_generator(fake_openai: FakeOpenAI) -> Callable[..., None]:
    """Queue one or more `generate_node` JSON responses.

    Each call accepts (answer: str, claims: list[Claim | dict]) tuples.
    """
    def _enq(*drafts: tuple[str, list[Claim | dict[str, Any]]]) -> None:
        for answer, claims in drafts:
            payload = {
                "answer": answer,
                "claims": [
                    c.model_dump() if isinstance(c, Claim) else c
                    for c in claims
                ],
            }
            fake_openai.queue(json.dumps(payload))
    return _enq


@pytest.fixture()
def factories() -> dict[str, Callable[..., Any]]:
    """Tiny grab-bag so tests don't reimport fakes."""
    return {
        "make_chunk": make_chunk,
        "metric_row": metric_row,
        "relation_row": relation_row,
        "Claim": Claim,
    }


# Auto-clean any cached settings between tests so env tweaks land
@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    from finagent.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
