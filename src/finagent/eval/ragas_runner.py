"""Run the agent against the eval set and report Ragas + native metrics.

Native metrics (always computed):
  - mean_hallucination_score (from audit node)
  - mean_context_precision (audit-derived)
  - mean_iterations
  - cypher_used_ratio

Ragas metrics (best-effort; imports lazily):
  - faithfulness
  - answer_relevancy
  - context_recall
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from statistics import mean

from rich.console import Console
from rich.table import Table

from finagent.agents.graph import run as run_agent
from finagent.eval.dataset import DATASET
from finagent.logging_setup import get_logger

log = get_logger(__name__)
console = Console()


def run_eval(output_dir: Path = Path("eval_runs")) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id = f"run-{timestamp}"

    rows: list[dict] = []
    for item in DATASET:
        log.info("Eval: %s", item.question[:60])
        state = run_agent(item.question, ticker=item.expected_ticker)
        audit = state.get("audit")
        rows.append(
            {
                "question": item.question,
                "ticker": item.expected_ticker,
                "answer": state.get("final_answer", ""),
                "reference": item.reference,
                "contexts": [c["text"] for c in state.get("vector_chunks", [])],
                "iterations": state.get("iteration", 0),
                "halluc": audit.hallucination_score if audit else None,
                "precision": audit.context_precision if audit else None,
                "cypher_used": bool(state.get("cypher_used")),
            }
        )

    native = _native_metrics(rows)
    ragas_metrics = _maybe_run_ragas(rows)

    summary = {
        "run_id": run_id,
        "n_items": len(rows),
        "native": native,
        "ragas": ragas_metrics,
        "items": rows,
    }
    out = output_dir / f"{run_id}.json"
    out.write_text(json.dumps(summary, indent=2, default=str))
    log.info("Eval written to %s", out)
    _print_summary(native, ragas_metrics, len(rows))
    return summary


def _native_metrics(rows: list[dict]) -> dict:
    h = [r["halluc"] for r in rows if r["halluc"] is not None]
    p = [r["precision"] for r in rows if r["precision"] is not None]
    return {
        "mean_hallucination_score": round(mean(h), 4) if h else None,
        "mean_context_precision": round(mean(p), 4) if p else None,
        "mean_iterations": round(mean(r["iterations"] for r in rows), 2),
        "cypher_used_ratio": round(sum(r["cypher_used"] for r in rows) / len(rows), 2),
    }


def _maybe_run_ragas(rows: list[dict]) -> dict | None:
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import (
            answer_relevancy,
            context_recall,
            faithfulness,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("Ragas unavailable: %s", e)
        return None

    ds = Dataset.from_list(
        [
            {
                "question": r["question"],
                "answer": r["answer"],
                "contexts": r["contexts"],
                "ground_truth": r["reference"],
            }
            for r in rows
        ]
    )
    try:
        result = evaluate(
            ds, metrics=[faithfulness, answer_relevancy, context_recall]
        )
        return {k: round(float(v), 4) for k, v in result.to_pandas().mean(numeric_only=True).items()}
    except Exception as e:  # noqa: BLE001
        log.warning("Ragas evaluation failed: %s", e)
        return None


def _print_summary(native: dict, ragas: dict | None, n: int) -> None:
    table = Table(title=f"FinAgent eval — {n} items")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    for k, v in native.items():
        table.add_row(k, str(v))
    if ragas:
        for k, v in ragas.items():
            table.add_row(f"ragas.{k}", str(v))
    console.print(table)


if __name__ == "__main__":
    run_eval()
