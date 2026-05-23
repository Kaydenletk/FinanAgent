"""Qdrant client — collection bootstrap, upsert chunks, semantic search."""
from __future__ import annotations

from dataclasses import dataclass

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from finagent.config import get_settings
from finagent.logging_setup import get_logger

log = get_logger(__name__)

# text-embedding-3-small = 1536 dims; -3-large = 3072
EMBEDDING_DIMS = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}


@dataclass
class ChunkPayload:
    chunk_id: str
    filing_id: str
    ticker: str
    page: int
    section: str
    text: str


class QdrantStore:
    def __init__(self) -> None:
        s = get_settings()
        self._client = QdrantClient(
            url=s.qdrant_url, api_key=s.qdrant_api_key or None
        )
        self._collection = s.qdrant_collection
        self._dims = EMBEDDING_DIMS.get(s.openai_embedding_model, 1536)

    def ensure_collection(self) -> None:
        existing = {c.name for c in self._client.get_collections().collections}
        if self._collection in existing:
            return
        self._client.create_collection(
            collection_name=self._collection,
            vectors_config=qm.VectorParams(size=self._dims, distance=qm.Distance.COSINE),
        )
        # Payload indexes for filtered hybrid
        for field in ("ticker", "filing_id", "section"):
            self._client.create_payload_index(
                collection_name=self._collection,
                field_name=field,
                field_schema=qm.PayloadSchemaType.KEYWORD,
            )
        log.info("Qdrant collection '%s' created (dims=%d)", self._collection, self._dims)

    def wipe(self) -> None:
        if self._collection in {c.name for c in self._client.get_collections().collections}:
            self._client.delete_collection(self._collection)
        log.warning("Qdrant collection '%s' wiped", self._collection)

    def upsert_chunks(
        self, chunks: list[ChunkPayload], embeddings: list[list[float]]
    ) -> None:
        assert len(chunks) == len(embeddings), "chunks/embeddings length mismatch"
        points = [
            qm.PointStruct(
                id=hash(c.chunk_id) & ((1 << 63) - 1),  # Qdrant int64 id
                vector=vec,
                payload={
                    "chunk_id": c.chunk_id,
                    "filing_id": c.filing_id,
                    "ticker": c.ticker,
                    "page": c.page,
                    "section": c.section,
                    "text": c.text,
                },
            )
            for c, vec in zip(chunks, embeddings, strict=True)
        ]
        self._client.upsert(collection_name=self._collection, points=points)

    def search(
        self,
        query_vec: list[float],
        top_k: int = 8,
        ticker: str | None = None,
    ) -> list[dict]:
        flt = None
        if ticker:
            flt = qm.Filter(
                must=[qm.FieldCondition(key="ticker", match=qm.MatchValue(value=ticker))]
            )
        # qdrant-client >=1.13 deprecated `.search`; use `query_points`
        resp = self._client.query_points(
            collection_name=self._collection,
            query=query_vec,
            limit=top_k,
            query_filter=flt,
            with_payload=True,
        )
        return [{"score": h.score, **(h.payload or {})} for h in resp.points]
