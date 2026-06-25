"""Fetch recent SEC filings for watchlist via EDGAR REST API (no auth required)."""

import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import requests
import yaml
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent
RAW_FILINGS = ROOT / "raw" / "filings"

EDGAR_BASE = "https://data.sec.gov"
EDGAR_ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
HEADERS = {"User-Agent": "quant_brain personal-use ncadsxhus@gmail.com"}


def load_config() -> tuple[list[str], dict[str, str], list[str]]:
    with open(ROOT / "config" / "config.yaml") as f:
        cfg = yaml.safe_load(f)
    with open(ROOT / "config" / "sources.yaml") as f:
        src = yaml.safe_load(f)
    return cfg["watchlist"], src.get("cik_map", {}), cfg["ingestion"]["filing_types"]


def _get_filings_in_range(
    cik: str, filing_types: list[str], start_date: str, end_date: str
) -> list[dict]:
    url = f"{EDGAR_BASE}/submissions/CIK{cik}.json"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        console.print(f"[yellow]EDGAR submissions error CIK {cik}: {e}[/yellow]")
        return []

    filings = data.get("filings", {}).get("recent", {})
    forms = filings.get("form", [])
    dates = filings.get("filingDate", [])
    accessions = filings.get("accessionNumber", [])
    primary_docs = filings.get("primaryDocument", [])

    results = []
    for form, filed, accession, doc in zip(forms, dates, accessions, primary_docs):
        if form in filing_types and start_date <= filed <= end_date:
            results.append({"form": form, "date": filed, "accession": accession, "doc": doc})
    return results


def _fetch_filing_text(cik: str, accession: str, doc: str) -> str:
    acc_clean = accession.replace("-", "")
    url = f"{EDGAR_ARCHIVE}/{cik.lstrip('0')}/{acc_clean}/{doc}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        text = resp.text
        # Strip HTML/XML tags
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        # Trim to first 8000 chars to keep token costs reasonable
        return text[:8000]
    except Exception as e:
        return f"[Error fetching filing: {e}]"


def _save_filings(
    ticker: str,
    cik: str,
    filings: list[dict],
    dry_run: bool,
) -> list[Path]:
    ticker_dir = RAW_FILINGS / ticker
    saved: list[Path] = []
    for filing in filings:
        filename = f"{filing['form'].replace('/', '_')}_{filing['date']}.md"
        filepath = ticker_dir / filename

        if filepath.exists():
            continue

        text = _fetch_filing_text(cik, filing["accession"], filing["doc"])
        content = (
            f"# {ticker} — {filing['form']} ({filing['date']})\n\n"
            f"**Form**: {filing['form']}  \n"
            f"**Filed**: {filing['date']}  \n"
            f"**Accession**: {filing['accession']}\n\n"
            f"## Filing Content\n\n{text}\n"
        )

        if not dry_run:
            ticker_dir.mkdir(parents=True, exist_ok=True)
            filepath.write_text(content, encoding="utf-8")

        saved.append(filepath)
        console.print(f"  [green]{ticker}[/green] {filing['form']} {filing['date']}")
        time.sleep(0.15)  # EDGAR rate limit: ~10 req/s
    return saved


def fetch(dry_run: bool = False, tickers: list[str] | None = None) -> list[Path]:
    watchlist, cik_map, filing_types = load_config()
    if tickers is not None:
        watchlist = tickers
    start_date = (date.today() - timedelta(days=7)).isoformat()
    end_date = date.today().isoformat()
    saved: list[Path] = []

    for ticker in watchlist:
        cik = cik_map.get(ticker)
        if not cik:
            continue
        filings = _get_filings_in_range(cik, filing_types, start_date, end_date)
        saved.extend(_save_filings(ticker, cik, filings, dry_run))

    return saved


def fetch_range(
    start_date: str,
    end_date: str,
    dry_run: bool = False,
    tickers: list[str] | None = None,
) -> list[Path]:
    """Fetch all filings for the watchlist within an arbitrary date range."""
    watchlist, cik_map, filing_types = load_config()
    if tickers is not None:
        watchlist = tickers
    saved: list[Path] = []

    for ticker in watchlist:
        cik = cik_map.get(ticker)
        if not cik:
            continue
        filings = _get_filings_in_range(cik, filing_types, start_date, end_date)
        if filings:
            console.print(f"  [cyan]{ticker}[/cyan] {len(filings)} filings in range")
        saved.extend(_save_filings(ticker, cik, filings, dry_run))

    return saved
