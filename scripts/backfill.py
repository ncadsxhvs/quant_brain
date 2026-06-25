"""Backfill historical data from a start date into raw/.

Usage:
  python scripts/backfill.py --start 2025-01-01
  python scripts/backfill.py --start 2025-01-01 --end 2025-12-31 --skip-wiki
  python scripts/backfill.py --start 2025-01-01 --dry-run
"""

import sys
from datetime import date
from pathlib import Path

import click
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from ingestion import earnings_calendar, market_data, sec_filings

console = Console()


def _section(title: str):
    console.print(Rule(f"[bold]{title}[/bold]", style="blue"))


@click.command()
@click.option("--start", required=True, help="Start date in YYYY-MM-DD format (e.g. 2025-01-01)")
@click.option("--end", default=None, help="End date in YYYY-MM-DD (default: today)")
@click.option("--dry-run", is_flag=True, help="Fetch data but do not write files or update wiki.")
@click.option("--skip-wiki", is_flag=True, help="Write raw files but skip wiki ingestion.")
@click.option("--tickers", default=None,
              help="Comma-separated tickers to backfill (overrides config.yaml watchlist for this run).")
def main(start: str, end: str | None, dry_run: bool, skip_wiki: bool, tickers: str | None):
    end = end or date.today().isoformat()
    ticker_list = [t.strip().upper() for t in tickers.split(",")] if tickers else None

    console.print(Rule("[bold green]quant_brain backfill[/bold green]"))
    console.print(f"  Range: [cyan]{start}[/cyan] → [cyan]{end}[/cyan]")
    if ticker_list:
        console.print(f"  Tickers: [cyan]{','.join(ticker_list)}[/cyan] (config.yaml watchlist ignored)")
    if dry_run:
        console.print("  [yellow]Dry run — no files will be written[/yellow]")
    console.print()

    all_files = []

    # --- Market data: daily OHLCV price history ---
    _section("Market Data (price history)")
    try:
        files = market_data.fetch_historical(start, end, dry_run=dry_run, tickers=ticker_list)
        console.print(f"  {len(files)} price history file(s)")
        all_files.extend(files)
    except Exception as e:
        console.print(f"[red]Market data backfill failed: {e}[/red]")

    # --- SEC filings: all filings in date range ---
    _section("SEC Filings")
    try:
        files = sec_filings.fetch_range(start, end, dry_run=dry_run, tickers=ticker_list)
        console.print(f"  {len(files)} filing(s) saved")
        all_files.extend(files)
    except Exception as e:
        console.print(f"[red]SEC filings backfill failed: {e}[/red]")

    # --- Earnings history: past earnings dates + EPS actuals ---
    _section("Earnings History")
    try:
        files = earnings_calendar.fetch_historical(start, end, dry_run=dry_run, tickers=ticker_list)
        console.print(f"  {len(files)} earnings history file(s)")
        all_files.extend(files)
    except Exception as e:
        console.print(f"[red]Earnings history backfill failed: {e}[/red]")

    # --- News: not available for backfill ---
    _section("News")
    console.print(
        "  [yellow]Skipped[/yellow] — RSS feeds only carry recent articles. "
        "Historical news backfill requires a paid API (NewsAPI, Finnhub, etc.)."
    )

    # --- Summary ---
    console.print(Rule())
    console.print(f"[bold green]Backfill complete[/bold green] — {len(all_files)} file(s) written")

    if dry_run:
        console.print("[yellow]Dry run — skipping wiki ingest.[/yellow]")
        return

    if skip_wiki:
        console.print("[yellow]--skip-wiki set — skipping wiki ingest.[/yellow]")
        return

    if not all_files:
        console.print("[yellow]No new files — nothing to ingest into wiki.[/yellow]")
        return

    _section("Wiki Ingest")
    try:
        from agent.wiki_ingest import ingest
        ingest(all_files)
    except Exception as e:
        console.print(f"[red]Wiki ingest failed: {e}[/red]")
        raise


if __name__ == "__main__":
    main()
