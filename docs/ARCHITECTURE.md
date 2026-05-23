# FinAgent — Architecture

## 1. Three-tier layout

```
┌──────────────────────────────────────────────────────────────┐
│  Presentation                                                │
│    Streamlit terminal · streamlit-agraph for knowledge map   │
└─────────────────────────────┬────────────────────────────────┘
                              │
┌─────────────────────────────┴────────────────────────────────┐
│  Orchestration (LangGraph)                                   │
│    router → retrieve → generate → audit → finalize           │
│                              ↑          │                    │
│                              └──correct─┘  (≤ MAX_ITER)      │
└──────────┬───────────────────────────┬───────────────────────┘
           │                           │
┌──────────▼──────────┐    ┌───────────▼──────────────────┐
│  Retrieval          │    │  LLM                          │
│   Hybrid (BM25 +    │    │   OpenAI gpt-4o-mini          │
│   Vector + RRF +    │    │   structured outputs          │
│   Cohere rerank)    │    └───────────────────────────────┘
│   Cypher templates  │
│   + LLM-Cypher      │
│     fallback        │
└─────┬───────────┬───┘
      │           │
┌─────▼───┐  ┌────▼─────┐
│ Qdrant  │  │  Neo4j   │
│ vectors │  │  graph   │
└─────────┘  └──────────┘
```

## 2. Data model

### Neo4j

| Label | Properties |
|-------|------------|
| `Company` | `name` (unique), `ticker` |
| `Filing` | `id` (unique), `form_type`, `filed_at`, `accession`, `ticker` |
| `Chunk` | `id` (unique), `page`, `section`, `text_preview` |
| `Metric` | `name`, `value`, `unit`, `kind` (revenue/liability/asset/...) |
| `Person` | `name` (unique) |
| `Institution` | `name` (unique) |
| `Risk`, `Product`, `Date` | `name` |

Relationship taxonomy is canonical: `HAS_LIABILITY`, `HAS_REVENUE`, `HAS_ASSET`, `HAS_EXPENSE`, `EMPLOYS`, `MANAGES`, `AUDITED_BY`, `EXPOSED_TO`, `REPORTED_ON`, `OPERATES_IN`, plus structural `FILED`, `CONTAINS`, `MENTIONS`.

### Qdrant

Single collection `finagent_filings`, cosine distance, dims auto-sized to the configured embedding model. Payload fields are indexed (KEYWORD) for `ticker`, `filing_id`, `section` to allow filtered hybrid search.

## 3. Audit loop in pseudocode

```python
for claim in claims:
    if any cited chunk_id is missing from retrieved set:
        status = "unsupported"
    elif claim.metric_value is None:
        status = "verified"
    elif a graph Metric matches within 2 % tolerance:
        status = "verified"
    elif graph has metrics but none match:
        status = "discrepancy"   # triggers self-correction
    else:
        status = "unsupported"   # nothing to disprove against

hallucination = (# non-verified) / (# claims)
needs_correction = hallucination > 0 and iteration < MAX_ITERATIONS
```

MAX_ITERATIONS is intentionally low (2). Bounded loops keep cost and latency predictable, and one corrective pass empirically clears typical magnitude-order mistakes (`$50M` → `$50B`).

## 4. Safety on LLM-generated Cypher

`retrieval/cypher.py` enforces:

- Generator system prompt asks for JSON `{cypher, params}` only.
- Regex blocks `CREATE | MERGE | DELETE | SET | REMOVE | LOAD | CALL | DROP | ALTER`.
- Cypher must contain `MATCH`.
- Templates are preferred — the LLM fallback only fires when templates return nothing.

## 5. Ingestion ordering

1. `download_10k(ticker)` — primary submission HTML to `data/raw/sec-edgar-filings/...`.
2. `parse_10k_html` — bs4 strip → section split (16 Item headers) → ~600-token sentence-window chunks with overlap.
3. Neo4j `Company / Filing / Chunk` skeleton MERGE.
4. Embed all chunks → Qdrant upsert.
5. LLM extraction on the 8 information-dense sections (skip TOC / cover / exhibits).
6. Neo4j upsert of `entities` + `relations`, with `Chunk -[:MENTIONS]-> entity` evidence edges.

## 6. Evaluation

Two layers:

| Native (always)        | Ragas (best-effort) |
|------------------------|---------------------|
| `mean_hallucination_score` | `faithfulness`    |
| `mean_context_precision`   | `answer_relevancy`|
| `mean_iterations`          | `context_recall`  |
| `cypher_used_ratio`        |                    |

Outputs land in `eval_runs/run-<ts>.json` with per-item answers, citations, and contexts so a recruiter can diff iterations.

## 7. Cost notes

- Embedding model defaults to `text-embedding-3-small` (1536 dims).
- Extraction calls `gpt-4o-mini` on only ~50% of chunks (section filter).
- Audit is deterministic Python; no LLM cost.
- Self-correction at most doubles generator cost per request.
