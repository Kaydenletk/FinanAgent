"""Typer CLI.

Examples:
    finagent ingest --tickers AAPL,MSFT,TSLA
    finagent ask "Apple's debt exposure?" --ticker AAPL
    finagent eval
    finagent wipe
"""
from __future__ import annotations

import json

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from finagent.config import get_settings
from finagent.logging_setup import get_logger

log = get_logger(__name__)
console = Console()
app = typer.Typer(add_completion=False, no_args_is_help=True)


@app.command()
def ingest(
    tickers: str | None = typer.Option(None, help="Comma-separated ticker list"),
    limit: int = typer.Option(1, help="N most-recent 10-K filings per ticker"),
) -> None:
    """Download + parse + dual-store ingestion for selected tickers."""
    from finagent.ingestion.pipeline import ingest_ticker

    ticker_list = (
        [t.strip().upper() for t in tickers.split(",")] if tickers else get_settings().ticker_list
    )
    reports = []
    for t in ticker_list:
        reports.extend(ingest_ticker(t, limit=limit))

    table = Table(title="Ingestion report")
    table.add_column("Ticker")
    table.add_column("Filing")
    table.add_column("Chunks", justify="right")
    table.add_column("Entities", justify="right")
    table.add_column("Relations", justify="right")
    for r in reports:
        table.add_row(r.ticker, r.filing_id, str(r.chunks), str(r.entities), str(r.relations))
    console.print(table)


@app.command()
def ask(
    question: str = typer.Argument(...),
    ticker: str | None = typer.Option(None, "--ticker", "-t"),
    show_audit: bool = typer.Option(True, "--audit/--no-audit"),
) -> None:
    """Run a single analyst query through the LangGraph agent."""
    from finagent.agents.graph import run as run_agent

    state = run_agent(question, ticker=ticker)
    console.print(Panel(Markdown(state.get("final_answer", "_no answer_")), title="Answer"))

    if show_audit and state.get("audit"):
        audit = state["audit"]
        console.print(
            Panel(
                f"Hallucination score: {audit.hallucination_score * 100:.1f}%\n"
                f"Context precision: {audit.context_precision * 100:.1f}%\n"
                f"Iterations: {state.get('iteration', 0)}",
                title="Audit",
            )
        )
        for f in audit.findings:
            console.print(f"[{f.status}] {f.claim.text}  — {f.note}")


@app.command(name="eval")
def eval_cmd() -> None:
    """Run the Ragas + native eval harness over the curated dataset."""
    from finagent.eval.ragas_runner import run_eval

    run_eval()


@app.command()
def finbench(
    limit: int = typer.Option(20, "--n", "-n", help="Number of FinanceBench items to run"),
    seed_evidence: bool = typer.Option(
        True, "--seed/--no-seed",
        help="Seed FinanceBench evidence chunks into Qdrant before running (recommended)",
    ),
) -> None:
    """Run FinAgent against Patronus FinanceBench (open sample, 150 items).

    Scores: numeric_match (±0.5%), exact_match, audit_verified_rate.
    Reference baseline: GPT-4 reportedly ~19% accuracy on the full benchmark.
    """
    from finagent.eval.financebench import run_financebench

    rep = run_financebench(limit=limit, seed_evidence=seed_evidence)
    table = Table(title=f"FinanceBench results · {rep.run_id}")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Items run", str(rep.n_items))
    table.add_row("Numeric accuracy (±0.5%)", f"{rep.numeric_accuracy * 100:.1f}%")
    table.add_row("Exact-string accuracy", f"{rep.exact_accuracy * 100:.1f}%")
    table.add_row("Audit verified rate", f"{rep.audit_verified_rate * 100:.1f}%")
    table.add_row("Mean hallucination", f"{rep.mean_hallucination_score * 100:.1f}%")
    table.add_row("Mean iterations", f"{rep.mean_iterations:.2f}")
    console.print(table)
    console.print(f"[dim]Full per-item results in eval_runs/{rep.run_id}.json")


@app.command()
def seed() -> None:
    """Load synthetic demo data (3 tickers, ~15 chunks, 9 metrics) into Neo4j + Qdrant.

    No 10-K download, no LLM extraction. Use for local demos when you don't want
    to spend tokens or wait for SEC ingestion.
    """
    from finagent.ingestion.demo_seed import seed as run_seed

    report = run_seed()
    console.print(Panel(json.dumps(report, indent=2), title="Demo seed complete"))


@app.command(name="xbrl-pull")
def xbrl_pull(
    tickers: str | None = typer.Option(
        None, help="Comma-separated tickers (defaults to TICKERS env var)"
    ),
) -> None:
    """Pull XBRL CompanyFacts from SEC EDGAR and ground them as Neo4j Metric nodes.

    Each Metric is tagged with `provenance=xbrl`, fiscal year, accession, and
    audited flag. Replaces LLM-driven dollar-amount extraction with the SEC's
    own structured-data API — eliminating ~99.9 % of scaling errors per
    arXiv 2510.24402.
    """
    from finagent.ingestion.xbrl import ingest_all

    ticker_list = (
        [t.strip().upper() for t in tickers.split(",")] if tickers else None
    )
    reports = ingest_all(ticker_list)

    table = Table(title="XBRL CompanyFacts pull")
    table.add_column("Ticker")
    table.add_column("Company")
    table.add_column("Metrics", justify="right")
    table.add_column("Kinds")
    for r in reports:
        table.add_row(
            r.ticker,
            r.company,
            str(len(r.pulled)),
            ", ".join(f"{k}={v}" for k, v in r.summary().items()),
        )
    console.print(table)


@app.command()
def wipe(
    confirm: bool = typer.Option(False, "--yes", help="Confirm destructive wipe"),
) -> None:
    """Wipe Neo4j and Qdrant — destructive."""
    if not confirm:
        console.print("[red]Refusing to wipe without --yes")
        raise typer.Exit(code=1)
    from finagent.storage.neo4j_client import Neo4jClient
    from finagent.storage.qdrant_client import QdrantStore

    Neo4jClient().wipe()
    QdrantStore().wipe()
    console.print("[green]Stores wiped")


@app.command()
def status() -> None:
    """Show config + connectivity health."""
    s = get_settings()
    from finagent.storage.neo4j_client import Neo4jClient
    from finagent.storage.qdrant_client import QdrantStore

    try:
        Neo4jClient().run_cypher("RETURN 1 AS ok")
        neo_ok = True
    except Exception as e:  # noqa: BLE001
        neo_ok = False
        log.warning("Neo4j down: %s", e)
    try:
        QdrantStore().ensure_collection()
        qdr_ok = True
    except Exception as e:  # noqa: BLE001
        qdr_ok = False
        log.warning("Qdrant down: %s", e)

    info = {
        "model": s.openai_model,
        "embedding_model": s.openai_embedding_model,
        "neo4j": "ok" if neo_ok else "down",
        "qdrant": "ok" if qdr_ok else "down",
        "tickers": s.ticker_list,
        "data_dir": str(s.data_dir),
    }
    console.print(Panel(json.dumps(info, indent=2), title="FinAgent status"))


if __name__ == "__main__":
    app()
