"""OpenAI embedding helper with batching + retry."""
from __future__ import annotations

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from finagent.config import get_settings

_BATCH = 96  # OpenAI per-request cap is high; keep request size sane


class Embedder:
    def __init__(self) -> None:
        s = get_settings()
        self._client = OpenAI(api_key=s.openai_api_key)
        self._model = s.openai_embedding_model

    @retry(wait=wait_exponential(min=1, max=20), stop=stop_after_attempt(3), reraise=True)
    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH):
            batch = texts[i : i + _BATCH]
            resp = self._client.embeddings.create(model=self._model, input=batch)
            out.extend(d.embedding for d in resp.data)
        return out
