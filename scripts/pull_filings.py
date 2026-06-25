"""Pull SEC filings for every ticker in raw/ohlcv/ (or a passed --tickers list).

Auto-resolves missing CIKs against EDGAR company_tickers.json before fetching,
so the universe doesn't have to be manually mapped in sources.yaml first.

Usage:
  python scripts/pull_filings.py                            # all tickers in raw/ohlcv/
  python scripts/pull_filings.py --start 2023-01-01         # custom start
  python scripts/pull_filings.py --tickers AAPL,NVDA,AMD    # ad-hoc subset
  python scripts/pull_filings.py --dry-run                  # plan only
"""

import io
import sys
from datetime import date
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from ingestion import sec_filings  # noqa: E402

console = Console()
SOURCES_PATH = ROOT / "config" / "sources.yaml"
OHLCV_DIR = ROOT / "raw" / "ohlcv"
EDGAR_URL = "https://www.sec.gov/files/company_tickers.json"
UA = {"User-Agent": "quant_brain personal-use ncadsxhus@gmail.com"}


def _discover_universe() -> list[str]:
    paths = sorted(OHLCV_DIR.glob("*.json"))
    return [p.stem for p in paths if not p.stem.startswith("^")]


def _resolve_all_ciks(tickers: list[str]) -> dict[str, str]:
    """Fetch EDGAR ticker→CIK once, return mapping for the requested tickers."""
    r = requests.get(EDGAR_URL, headers=UA, timeout=30)
    r.raise_for_status()
    by_ticker = {
        (row.get("ticker") or "").upper(): str(row["cik_str"]).zfill(10)
        for row in r.json().values()
    }
    return {t: by_ticker[t] for t in tickers if t in by_ticker}


def _update_sources_cikmap(found: dict[str, str], dry_run: bool) -> int:
    from ruamel.yaml import YAML
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=2, offset=0)
    with open(SOURCES_PATH) as f:
        src = yaml.load(f)
    cik_map = src.get("cik_map") or {}
    added = 0
    for t, cik in found.items():
        if t not in cik_map:
            cik_map[t] = cik
            added += 1
    src["cik_map"] = cik_map
    if added and not dry_run:
        buf = io.StringIO()
        yaml.dump(src, buf)
        SOURCES_PATH.write_text(buf.getvalue(), encoding="utf-8")
    return added


@click.command()
@click.option("--start", default="2024-01-01", help="Filing date range start (YYYY-MM-DD).")
@click.option("--end", default=None, help="Filing date range end (default: today).")
@click.option("--tickers", default=None,
              help="Comma-separated tickers (default: every file under raw/ohlcv/).")
@click.option("--dry-run", is_flag=True, help="Plan only, no writes.")
def main(start: str, end: str | None, tickers: str | None, dry_run: bool):
    end = end or date.today().isoformat()
    universe = ([t.strip().upper() for t in tickers.split(",")]
                if tickers else _discover_universe())

    console.print(Rule("[bold green]pull_filings[/bold green]"))
    console.print(f"  Universe: [cyan]{len(universe)}[/cyan] tickers")
    console.print(f"  Range:    [cyan]{start}[/cyan] → [cyan]{end}[/cyan]")
    if dry_run:
        console.print("  [yellow]Dry run — no writes[/yellow]")

    console.print(Rule("Resolve CIKs"))
    found = _resolve_all_ciks(universe)
    unresolved = sorted(t for t in universe if t not in found)
    added = _update_sources_cikmap(found, dry_run)
    console.print(f"  resolved [green]{len(found)}[/green]; "
                  f"{added} newly added to sources.yaml")
    if unresolved:
        console.print(f"  [yellow]unresolved (will be skipped): {', '.join(unresolved)}[/yellow]")

    console.print(Rule("Fetch filings"))
    files = sec_filings.fetch_range(start, end, dry_run=dry_run, tickers=universe)
    console.print(Rule())
    console.print(f"[bold green]Done[/bold green] — {len(files)} new filings saved")


if __name__ == "__main__":
    main()
