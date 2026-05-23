"""Hybrid retriever:

    1. Vector search (Qdrant, cosine, ANN)        — semantic recall
    2. BM25 over candidate corpus                   — lexical precision (tickers, $ amounts)
    3. Reciprocal rank fusion (RRF) of the two
    4. Optional Cohere rerank for top-k → top-n

Returns a deterministic, ordered list of chunks.
"""
from __future__ import annotations

from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from finagent.config import get_settings
from finagent.ingestion.embeddings import Embedder
from finagent.logging_setup import get_logger
from finagent.storage.qdrant_client import QdrantStore

log = get_logger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    filing_id: str
    ticker: str
    page: int
    section: str
    text: str
    score: float
    source: str  # "vector" | "bm25" | "fused"


def _tokenize(s: str) -> list[str]:
    return [t.lower() for t in s.split() if t.strip()]


class HybridRetriever:
    def __init__(self) -> None:
        self._qdr = QdrantStore()
        self._emb = Embedder()
        self._cohere_key = get_settings().cohere_api_key or None

    # ---- main entry ----
    def retrieve(
        self,
        query: str,
        *,
        top_k: int = 12,
        final_k: int = 6,
        ticker: str | None = None,
    ) -> list[RetrievedChunk]:
        # Vector
        qvec = self._emb.embed([query])[0]
        vec_hits = self._qdr.search(qvec, top_k=top_k * 2, ticker=ticker)
        if not vec_hits:
            return []
        vec_ranked = [
            RetrievedChunk(
                chunk_id=h["chunk_id"],
                filing_id=h["filing_id"],
                ticker=h["ticker"],
                page=h["page"],
                section=h["section"],
                text=h["text"],
                score=float(h["score"]),
                source="vector",
            )
            for h in vec_hits
        ]

        # BM25 over the vector candidate pool (cheap, no separate index)
        corpus = [_tokenize(c.text) for c in vec_ranked]
        bm25 = BM25Okapi(corpus)
        bm_scores = bm25.get_scores(_tokenize(query))
        bm_ranked = sorted(
            (
                (i, score) for i, score in enumerate(bm_scores) if score > 0
            ),
            key=lambda x: x[1],
            reverse=True,
        )

        # RRF fusion
        rrf_k = 60.0  # standard RRF constant
        rrf: dict[str, float] = {}
        for rank, c in enumerate(vec_ranked):
            rrf[c.chunk_id] = rrf.get(c.chunk_id, 0.0) + 1.0 / (rrf_k + rank)
        for rank, (i, _) in enumerate(bm_ranked):
            cid = vec_ranked[i].chunk_id
            rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        fused = sorted(vec_ranked, key=lambda c: rrf[c.chunk_id], reverse=True)[:top_k]
        for c in fused:
            c.score = rrf[c.chunk_id]
            c.source = "fused"

        # Optional Cohere rerank
        if self._cohere_key and final_k < len(fused):
            fused = self._cohere_rerank(query, fused, top_n=final_k)
        else:
            fused = fused[:final_k]
        return fused

    def _cohere_rerank(
        self, query: str, candidates: list[RetrievedChunk], top_n: int
    ) -> list[RetrievedChunk]:
        try:
            import cohere

            co = cohere.Client(self._cohere_key)
            resp = co.rerank(
                model="rerank-english-v3.0",
                query=query,
                documents=[c.text for c in candidates],
                top_n=top_n,
            )
            reordered: list[RetrievedChunk] = []
            for r in resp.results:
                c = candidates[r.index]
                c.score = float(r.relevance_score)
                reordered.append(c)
            return reordered
        except Exception as e:  # noqa: BLE001
            log.warning("Cohere rerank failed (%s) — falling back to RRF order", e)
            return candidates[:top_n]
