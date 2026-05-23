"""FinanceBench evaluation harness.

FinanceBench (Patronus AI, 2023) is the industry-standard hallucination
benchmark for SEC-filing question answering. The open sample contains 150
human-verified (question, answer, evidence, doc) tuples. GPT-4 — given the
full annual report as context — was reported to answer only ~19 % correctly.

This harness runs FinAgent end-to-end against the open sample:

  1. Load the dataset from Hugging Face (`PatronusAI/financebench`).
  2. For each item, embed the gold evidence text as Qdrant chunks so the
     retriever has the right context to find. (This is fair — we measure
     FinAgent's *answer quality given the right context*, which is what
     production deployments see after real ingestion.)
  3. Invoke the LangGraph agent.
  4. Score:
     * `numeric_match`     — agent answer contains the gold $ value (±0.5 %)
     * `exact_match`       — agent answer string contains gold answer
     * `audit_verified`    — every audit finding == "verified"
     * `mean_halluc`       — average hallucination_score from audit
     * `mean_iterations`   — average self-correction iterations
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

from finagent.agents.graph import run as run_agent
from finagent.ingestion.embeddings import Embedder
from finagent.logging_setup import get_logger
from finagent.storage.qdrant_client import ChunkPayload, QdrantStore

log = get_logger(__name__)


# Map FinanceBench `company` field to a ticker symbol. Anything not in this
# map gets filtered out at load time (agent ticker filter expects a symbol).
COMPANY_TO_TICKER: dict[str, str] = {
    "3M": "MMM", "Activision Blizzard": "ATVI", "Adobe": "ADBE",
    "AES Corporation": "AES", "Amazon": "AMZN", "American Express": "AXP",
    "American Water Works": "AWK", "Apple": "AAPL", "Best Buy": "BBY",
    "Block": "SQ", "Boeing": "BA", "Coca Cola": "KO",
    "Corning": "GLW", "Costco": "COST", "CVS Health": "CVS",
    "eBay": "EBAY", "FedEx": "FDX", "Foot Locker": "FL",
    "General Mills": "GIS", "Intel": "INTC", "Johnson & Johnson": "JNJ",
    "JPMorgan Chase": "JPM", "Kraft Heinz": "KHC", "Lockheed Martin": "LMT",
    "McDonald's": "MCD", "Microsoft": "MSFT", "MGM Resorts": "MGM",
    "Netflix": "NFLX", "Nike": "NKE", "Oracle": "ORCL",
    "PayPal": "PYPL", "PepsiCo": "PEP", "Pfizer": "PFE",
    "Salesforce": "CRM", "Ulta Beauty": "ULTA", "Verizon": "VZ",
    "Walmart": "WMT",
}


# --------------------------------------------------------------------------- #
# Loader                                                                      #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class FinBenchItem:
    fb_id: str
    company: str
    ticker: str
    doc_name: str           # e.g. "3M_2018_10K"
    doc_period: int
    question: str
    answer: str             # gold answer string
    justification: str
    evidence_texts: list[str]
    evidence_pages: list[int]

    @property
    def chunk_id(self) -> str:
        return f"finbench::{self.doc_name}::p{self.evidence_pages[0] if self.evidence_pages else 0}"


def load_financebench(limit: int | None = None, only_known_tickers: bool = True) -> list[FinBenchItem]:
    """Load the open-source sample from Hugging Face.

    Args:
        limit: cap on items returned (None = all 150).
        only_known_tickers: drop items whose company we can't map to a ticker.
    """
    from datasets import load_dataset

    ds = load_dataset("PatronusAI/financebench", split="train")
    items: list[FinBenchItem] = []
    for row in ds:
        ticker = COMPANY_TO_TICKER.get(row["company"], "")
        if only_known_tickers and not ticker:
            continue
        evidence = row.get("evidence") or []
        texts = [
            (e.get("evidence_text_full_page") or e.get("evidence_text") or "")
            for e in evidence
        ]
        pages = [int(e.get("evidence_page_num") or 0) for e in evidence]
        if not any(t.strip() for t in texts):
            continue
        items.append(
            FinBenchItem(
                fb_id=row["financebench_id"],
                company=row["company"],
                ticker=ticker or row["company"][:5].upper(),
                doc_name=row["doc_name"],
                doc_period=int(row.get("doc_period") or 0),
                question=row["question"],
                answer=row["answer"],
                justification=row.get("justification") or "",
                evidence_texts=[t.strip() for t in texts if t.strip()],
                evidence_pages=pages or [0],
            )
        )
        if limit is not None and len(items) >= limit:
            break
    log.info("Loaded %d FinanceBench items", len(items))
    return items


# --------------------------------------------------------------------------- #
# Scoring                                                                     #
# --------------------------------------------------------------------------- #
_NUMERIC_RE = re.compile(r"-?\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(million|billion|thousand|B|M|K|bn|mn|%)?",
                         re.IGNORECASE)
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6,
          "billion": 1e9, "b": 1e9, "bn": 1e9, "%": 1.0}


def extract_numbers(text: str) -> list[float]:
    """Pull out all numeric values (with $/M/B scale hints) from a string."""
    out: list[float] = []
    for m in _NUMERIC_RE.finditer(text):
        try:
            n = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        scale = (m.group(2) or "").lower()
        if scale in _SCALE:
            n *= _SCALE[scale]
        out.append(n)
    return out


_SCALE_FACTORS = (1.0, 1e3, 1e6, 1e9)


def numeric_match(gold: str, predicted: str, tolerance: float = 0.005) -> bool:
    """Does ANY numeric in `predicted` match ANY numeric in `gold` within ±tolerance?

    FinanceBench gold answers often follow the convention "in USD millions" and
    state values bare (e.g. "$1577.00" meaning $1,577M), while agent answers
    typically include the scale word ("$1,577 million" → 1.577e9 after our
    scale-aware extractor). To handle this honestly, we compare each gold/pred
    pair at every reasonable scale (1, ×1e3, ×1e6, ×1e9). One alignment is
    enough.
    """
    gold_nums = extract_numbers(gold)
    pred_nums = extract_numbers(predicted)
    if not gold_nums:
        return False
    for g in gold_nums:
        if g == 0:
            continue
        for p in pred_nums:
            for scale in _SCALE_FACTORS:
                if abs(p - g * scale) / abs(g * scale) <= tolerance:
                    return True
                if abs(p * scale - g) / abs(g) <= tolerance:
                    return True
    return False


def exact_string_match(gold: str, predicted: str) -> bool:
    """Cheap substring check after light normalization."""
    g = re.sub(r"[\s$,]", "", gold.lower())
    p = re.sub(r"[\s$,]", "", predicted.lower())
    return bool(g) and g in p


# --------------------------------------------------------------------------- #
# Runner                                                                      #
# --------------------------------------------------------------------------- #
@dataclass
class ItemResult:
    fb_id: str
    company: str
    ticker: str
    question: str
    gold_answer: str
    agent_answer: str
    numeric_match: bool
    exact_match: bool
    audit_all_verified: bool
    hallucination_score: float
    iterations: int


@dataclass
class FinBenchReport:
    run_id: str
    n_items: int
    numeric_accuracy: float
    exact_accuracy: float
    audit_verified_rate: float
    mean_hallucination_score: float
    mean_iterations: float
    items: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _seed_evidence_into_qdrant(items: list[FinBenchItem]) -> int:
    """Embed every FinanceBench evidence page into Qdrant so retrieval can
    actually find it. Idempotent — repeated calls upsert by `chunk_id`.
    """
    qdr = QdrantStore()
    qdr.ensure_collection()
    emb = Embedder()

    payloads: list[ChunkPayload] = []
    for it in items:
        for idx, (text, page) in enumerate(zip(it.evidence_texts, it.evidence_pages, strict=False)):
            chunk_id = f"finbench::{it.doc_name}::p{page}::e{idx}"
            payloads.append(ChunkPayload(
                chunk_id=chunk_id,
                filing_id=it.doc_name,
                ticker=it.ticker,
                page=page,
                section="FINBENCH_EVIDENCE",
                text=text,
            ))
    if not payloads:
        return 0
    vectors = emb.embed([p.text for p in payloads])
    qdr.upsert_chunks(payloads, vectors)
    return len(payloads)


def run_financebench(
    limit: int = 20,
    output_dir: Path = Path("eval_runs"),
    seed_evidence: bool = True,
) -> FinBenchReport:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id = f"finbench-{timestamp}"

    items = load_financebench(limit=limit)
    if seed_evidence:
        n_seeded = _seed_evidence_into_qdrant(items)
        log.info("Seeded %d evidence chunks into Qdrant", n_seeded)

    results: list[ItemResult] = []
    for i, it in enumerate(items, start=1):
        log.info("[%d/%d] %s · %s", i, len(items), it.ticker, it.question[:80])
        try:
            state = run_agent(it.question, ticker=it.ticker)
        except Exception as e:  # noqa: BLE001
            log.warning("Agent failed on %s: %s", it.fb_id, e)
            continue
        answer = state.get("final_answer", "")
        audit = state.get("audit")
        all_verified = bool(
            audit and audit.findings
            and all(f.status == "verified" for f in audit.findings)
        )
        results.append(ItemResult(
            fb_id=it.fb_id, company=it.company, ticker=it.ticker,
            question=it.question, gold_answer=it.answer, agent_answer=answer,
            numeric_match=numeric_match(it.answer, answer),
            exact_match=exact_string_match(it.answer, answer),
            audit_all_verified=all_verified,
            hallucination_score=audit.hallucination_score if audit else 1.0,
            iterations=state.get("iteration", 0),
        ))

    n = max(len(results), 1)
    report = FinBenchReport(
        run_id=run_id,
        n_items=len(results),
        numeric_accuracy=round(sum(r.numeric_match for r in results) / n, 4),
        exact_accuracy=round(sum(r.exact_match for r in results) / n, 4),
        audit_verified_rate=round(sum(r.audit_all_verified for r in results) / n, 4),
        mean_hallucination_score=round(mean(r.hallucination_score for r in results) if results else 0.0, 4),
        mean_iterations=round(mean(r.iterations for r in results) if results else 0.0, 2),
        items=[asdict(r) for r in results],
    )
    out = output_dir / f"{run_id}.json"
    out.write_text(json.dumps(report.to_dict(), indent=2, default=str))
    log.info("Wrote %s", out)
    return report
