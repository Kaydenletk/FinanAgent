"""SEC EDGAR fetch for 10-K filings — wraps sec-edgar-downloader."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sec_edgar_downloader import Downloader

from finagent.config import get_settings
from finagent.logging_setup import get_logger

log = get_logger(__name__)

# SEC requires identifying User-Agent: "Sample Company Name AdminContact@example.com"
COMPANY_NAMES = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "TSLA": "Tesla, Inc.",
    "GOOGL": "Alphabet Inc.",
    "AMZN": "Amazon.com, Inc.",
    "META": "Meta Platforms, Inc.",
    "NVDA": "NVIDIA Corporation",
}


@dataclass
class FilingFile:
    ticker: str
    company_name: str
    form_type: str
    accession: str
    filed_at: str
    path: Path

    @property
    def filing_id(self) -> str:
        return f"{self.ticker}-{self.form_type}-{self.accession}"


def download_10k(ticker: str, limit: int = 1) -> list[FilingFile]:
    """Download the most recent N 10-K filings for a ticker.

    Returns FilingFile records pointing to the primary submission file.
    """
    s = get_settings()
    # User-Agent must be "Name email@domain"; pass two args
    parts = s.sec_user_agent.split()
    email = next((p for p in parts if "@" in p), "ops@example.com")
    name = " ".join(p for p in parts if "@" not in p) or "FinAgent"

    dl = Downloader(name, email, str(s.raw_dir))
    log.info("Fetching %d × 10-K for %s", limit, ticker)
    dl.get("10-K", ticker, limit=limit, download_details=True)

    # downloader writes to <data>/sec-edgar-filings/<TICKER>/10-K/<accession>/
    base = s.raw_dir / "sec-edgar-filings" / ticker / "10-K"
    if not base.exists():
        log.warning("No 10-K filings found for %s", ticker)
        return []

    files: list[FilingFile] = []
    for accession_dir in sorted(base.iterdir(), reverse=True)[:limit]:
        primary = _find_primary_doc(accession_dir)
        if not primary:
            continue
        files.append(
            FilingFile(
                ticker=ticker,
                company_name=COMPANY_NAMES.get(ticker, ticker),
                form_type="10-K",
                accession=accession_dir.name,
                filed_at=_filed_date_from_accession(accession_dir.name),
                path=primary,
            )
        )
    return files


def _find_primary_doc(accession_dir: Path) -> Path | None:
    """Pick the primary submission HTML/TXT (largest .htm in dir)."""
    candidates = sorted(
        list(accession_dir.glob("*.htm")) + list(accession_dir.glob("*.html")),
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    if candidates:
        return candidates[0]
    txt = list(accession_dir.glob("*.txt"))
    return txt[0] if txt else None


def _filed_date_from_accession(accession: str) -> str:
    """Accession looks like 0000320193-24-000123 — date not embedded.

    Fall back to mtime of the dir at runtime; here we keep accession itself.
    """
    return accession
