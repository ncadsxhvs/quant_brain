"""Orchestrate daily data ingestion: fetch all sources, then ingest into wiki."""

import sys
import time
from pathlib import Path

import click
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from ingestion import earnings_calendar, market_data, news_fetcher, sec_filings

console = Console()


def _section(title: str):
    console.print(Rule(f"[bold]{title}[/bold]", style="blue"))


@click.command()
@click.option("--dry-run", is_flag=True, help="Fetch but do not write files or call wiki agent.")
@click.option("--skip-wiki", is_flag=True, help="Fetch data but skip wiki ingestion step.")
def main(dry_run: bool, skip_wiki: bool):
    start = time.time()
    console.print(Rule("[bold green]quant_brain daily ingest[/bold green]"))

    all_files: list[Path] = []

    _section("News")
    try:
        news = news_fetcher.fetch(dry_run=dry_run)
        console.print(f"  {len(news)} articles saved")
        all_files.extend(news)
    except Exception as e:
        console.print(f"[red]News fetch failed: {e}[/red]")

    _section("Market Data")
    try:
        mkt = market_data.fetch(dry_run=dry_run)
        console.print(f"  {len(mkt)} tickers saved")
        all_files.extend(mkt)
    except Exception as e:
        console.print(f"[red]Market data fetch failed: {e}[/red]")

    _section("Earnings Calendar")
    try:
        cal = earnings_calendar.fetch(dry_run=dry_run)
        console.print(f"  {len(cal)} calendar file(s) saved")
        all_files.extend(cal)
    except Exception as e:
        console.print(f"[red]Earnings calendar fetch failed: {e}[/red]")

    _section("SEC Filings")
    try:
        filings = sec_filings.fetch(dry_run=dry_run)
        console.print(f"  {len(filings)} filings saved")
        all_files.extend(filings)
    except Exception as e:
        console.print(f"[red]SEC filings fetch failed: {e}[/red]")

    elapsed = time.time() - start
    console.print(Rule())
    console.print(
        f"[bold green]Fetch complete[/bold green] — "
        f"{len(all_files)} files in {elapsed:.1f}s"
    )

    if dry_run:
        console.print("[yellow]Dry run — no files written, skipping wiki ingest.[/yellow]")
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
