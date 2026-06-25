"""Onboard a new ticker into quant_brain.

Idempotent: appends to config/config.yaml watchlist, backfills historical data,
files a wiki entity page, and logs the action.

Usage:
  python scripts/add_ticker.py NVDA
  python scripts/add_ticker.py NVDA --alias "Nvidia" --alias "GeForce"
  python scripts/add_ticker.py NVDA --backfill-start 2024-01-01
  python scripts/add_ticker.py NVDA --no-backfill
  python scripts/add_ticker.py NVDA --dry-run
"""

import io
import sys
from datetime import date, datetime
from pathlib import Path

import click
import requests
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from ingestion import earnings_calendar, market_data, sec_filings  # noqa: E402

console = Console()
CONFIG_PATH = ROOT / "config" / "config.yaml"
SOURCES_PATH = ROOT / "config" / "sources.yaml"
LOG_PATH = ROOT / "wiki" / "log.md"
EDGAR_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
EDGAR_UA = {"User-Agent": "quant_brain personal-use ncadsxhus@gmail.com"}


def _section(title: str):
    console.print(Rule(f"[bold]{title}[/bold]", style="blue"))


_LIST_ITEM = __import__("re").compile(r"^(?P<indent>[ \t]+)-\s+(?P<val>.+?)\s*$")


def _read_config_text() -> str:
    return CONFIG_PATH.read_text(encoding="utf-8")


def _write_config_text(text: str) -> None:
    CONFIG_PATH.write_text(text, encoding="utf-8")


def _parse_watchlist(text: str) -> list[str]:
    """Extract the YAML `watchlist:` list values without using a YAML library."""
    import yaml
    return yaml.safe_load(text).get("watchlist") or []


def _append_to_watchlist(text: str, ticker: str) -> tuple[str, bool]:
    """Append `- ticker` after the last list-item under `watchlist:`. Comment-safe.

    Returns (new_text, added).
    """
    import yaml
    wl = yaml.safe_load(text).get("watchlist") or []
    if ticker in wl:
        return text, False

    lines = text.splitlines(keepends=True)
    # Locate the `watchlist:` key line
    start = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("watchlist:") and not line.lstrip().startswith("#"):
            start = i
            break
    if start is None:
        raise RuntimeError("watchlist: key not found in config.yaml")

    # Find the indentation used by list items under watchlist
    list_indent = None
    last_item_idx = None
    for j in range(start + 1, len(lines)):
        m = _LIST_ITEM.match(lines[j])
        if m:
            list_indent = m.group("indent")
            last_item_idx = j
            continue
        # Stop at the next top-level key (zero-indent, ends with ":") or end of file
        stripped = lines[j].lstrip()
        if stripped and not stripped.startswith("#") and not lines[j].startswith(" "):
            break
    if last_item_idx is None or list_indent is None:
        # Empty watchlist — insert under the key with default 2-space indent
        list_indent = "  "
        insert_at = start + 1
    else:
        insert_at = last_item_idx + 1

    new_line = f"{list_indent}- {ticker}\n"
    new_lines = lines[:insert_at] + [new_line] + lines[insert_at:]
    return "".join(new_lines), True


def _append_news_aliases(text: str, ticker: str, aliases: tuple[str, ...]) -> tuple[str, int]:
    """Append aliases under news_aliases[ticker]. Comment-safe text edit.

    Returns (new_text, num_added).
    """
    if not aliases:
        return text, 0
    import yaml
    cfg = yaml.safe_load(text) or {}
    existing = list((cfg.get("news_aliases") or {}).get(ticker) or [])
    to_add = [a for a in aliases if a not in existing]
    if not to_add:
        return text, 0

    lines = text.splitlines(keepends=True)
    # Find news_aliases: key
    na_idx = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("news_aliases:") and not line.lstrip().startswith("#"):
            na_idx = i
            break

    # If news_aliases not present, append a new block at end-of-file
    if na_idx is None:
        block = ["\nnews_aliases:\n", f"  {ticker}:\n"]
        block += [f"    - \"{a}\"\n" for a in to_add]
        return text + "".join(block), len(to_add)

    # Find existing ticker subkey under news_aliases (indented exactly 2 from na_idx's indent)
    na_indent = len(lines[na_idx]) - len(lines[na_idx].lstrip())
    ticker_idx = None
    for j in range(na_idx + 1, len(lines)):
        # Stop at next top-level key
        if lines[j].rstrip() and not lines[j].startswith(" ") and not lines[j].lstrip().startswith("#"):
            break
        stripped = lines[j].lstrip()
        if stripped.startswith(f"{ticker}:") or stripped.startswith(f'"{ticker}":') or stripped.startswith(f"'{ticker}':"):
            indent = len(lines[j]) - len(stripped)
            if indent == na_indent + 2:
                ticker_idx = j
                break

    if ticker_idx is None:
        # Append a new ticker block at the end of news_aliases
        # Find end of news_aliases block
        end = len(lines)
        for j in range(na_idx + 1, len(lines)):
            if lines[j].rstrip() and not lines[j].startswith(" "):
                end = j
                break
        block = [f"  {ticker}:\n"] + [f"    - \"{a}\"\n" for a in to_add]
        new_lines = lines[:end] + block + lines[end:]
        return "".join(new_lines), len(to_add)

    # Append items under existing ticker subkey
    item_indent = None
    last_item_idx = ticker_idx
    for k in range(ticker_idx + 1, len(lines)):
        m = _LIST_ITEM.match(lines[k])
        if m:
            item_indent = m.group("indent")
            last_item_idx = k
            continue
        stripped = lines[k].lstrip()
        if stripped and not stripped.startswith("#") and not lines[k].startswith(" "):
            break
        # next dict key inside news_aliases breaks too
        if stripped and not stripped.startswith("-") and ":" in stripped and not stripped.startswith("#"):
            indent = len(lines[k]) - len(stripped)
            if indent <= na_indent + 2:
                break
    if item_indent is None:
        item_indent = " " * (na_indent + 4)
    add_lines = [f"{item_indent}- \"{a}\"\n" for a in to_add]
    new_lines = lines[:last_item_idx + 1] + add_lines + lines[last_item_idx + 1:]
    return "".join(new_lines), len(to_add)


def _resolve_cik(ticker: str) -> str | None:
    """Look up a ticker's CIK via the public EDGAR ticker map."""
    try:
        r = requests.get(EDGAR_TICKERS_URL, headers=EDGAR_UA, timeout=15)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        console.print(f"[yellow]CIK lookup failed: {e}[/yellow]")
        return None
    upper = ticker.upper()
    for row in data.values():
        if (row.get("ticker") or "").upper() == upper:
            return str(row["cik_str"]).zfill(10)
    return None


def _ensure_cik_in_sources(ticker: str, dry_run: bool) -> str | None:
    """Read sources.yaml, add an entry to cik_map[ticker] if missing, return the CIK."""
    if ticker.startswith("^"):
        return None
    from ruamel.yaml import YAML
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=2, offset=0)
    with open(SOURCES_PATH) as f:
        src = yaml.load(f)
    cik_map = src.get("cik_map") or {}
    if ticker in cik_map:
        return cik_map[ticker]
    cik = _resolve_cik(ticker)
    if not cik:
        console.print(f"  [yellow]CIK for {ticker} not found in EDGAR — SEC filings will be skipped[/yellow]")
        return None
    cik_map[ticker] = cik
    src["cik_map"] = cik_map
    if not dry_run:
        buf = io.StringIO()
        yaml.dump(src, buf)
        SOURCES_PATH.write_text(buf.getvalue(), encoding="utf-8")
    console.print(f"  [green]+[/green] sources.yaml: cik_map[{ticker}] = {cik}")
    return cik


def _append_log(line: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not LOG_PATH.exists():
        LOG_PATH.write_text("# Wiki Log\n\n", encoding="utf-8")
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line.rstrip() + "\n")


@click.command()
@click.argument("ticker")
@click.option("--alias", "aliases", multiple=True,
              help="News-matching alias (repeatable). E.g. --alias 'Nvidia' --alias 'GeForce'.")
@click.option("--backfill-start", default=None,
              help="Backfill start date (YYYY-MM-DD). Default: 2 years ago.")
@click.option("--no-backfill", is_flag=True,
              help="Update config.yaml only; do not fetch any data.")
@click.option("--dry-run", is_flag=True,
              help="Show planned actions without writing files.")
def main(ticker: str, aliases: tuple[str, ...],
         backfill_start: str | None, no_backfill: bool, dry_run: bool):
    ticker = ticker.strip().upper()
    start = backfill_start or (date.today().replace(year=date.today().year - 2)).isoformat()
    end = date.today().isoformat()

    console.print(Rule(f"[bold green]add_ticker[/bold green] [cyan]{ticker}[/cyan]"))
    console.print(f"  Backfill range: [cyan]{start}[/cyan] → [cyan]{end}[/cyan]")
    if dry_run:
        console.print("  [yellow]Dry run — no files will be written[/yellow]")
    console.print()

    # 1) config.yaml update — text-based, comment-safe
    _section("Config")
    text = _read_config_text()
    text, added = _append_to_watchlist(text, ticker)
    text, alias_added = _append_news_aliases(text, ticker, aliases)

    if added:
        console.print(f"  [green]+[/green] watchlist: added [bold]{ticker}[/bold]")
    else:
        console.print(f"  [dim]watchlist: {ticker} already present[/dim]")

    if alias_added:
        console.print(f"  [green]+[/green] news_aliases: added {alias_added} for {ticker}")
    elif aliases:
        console.print(f"  [dim]news_aliases: no new aliases (already present)[/dim]")

    if (added or alias_added) and not dry_run:
        _write_config_text(text)

    # 1b) sources.yaml — auto-resolve CIK so SEC filings work without manual setup
    _ensure_cik_in_sources(ticker, dry_run)

    # 2) Backfill
    all_files: list[Path] = []
    if no_backfill:
        console.print("  [yellow]--no-backfill set — skipping data fetch[/yellow]")
    else:
        _section("Market Data (price history)")
        try:
            files = market_data.fetch_historical(start, end, dry_run=dry_run, tickers=[ticker])
            all_files.extend(files)
            console.print(f"  {len(files)} price file(s)")
        except Exception as e:
            console.print(f"[red]market_data backfill failed: {e}[/red]")

        if not ticker.startswith("^"):
            _section("Earnings History")
            try:
                files = earnings_calendar.fetch_historical(start, end, dry_run=dry_run, tickers=[ticker])
                all_files.extend(files)
                console.print(f"  {len(files)} earnings file(s)")
            except Exception as e:
                console.print(f"[red]earnings backfill failed: {e}[/red]")

            _section("SEC Filings")
            try:
                files = sec_filings.fetch_range(start, end, dry_run=dry_run, tickers=[ticker])
                all_files.extend(files)
                console.print(f"  {len(files)} filing(s)")
            except Exception as e:
                console.print(f"[red]sec_filings backfill failed: {e}[/red]")

        _section("Today snapshot")
        try:
            files = market_data.fetch(dry_run=dry_run, tickers=[ticker])
            all_files.extend(files)
        except Exception as e:
            console.print(f"[red]today snapshot failed: {e}[/red]")

    # 3) Wiki ingest
    console.print(Rule())
    if dry_run:
        console.print(f"[yellow]Dry run complete — would write {len(all_files)} files[/yellow]")
        return

    if all_files:
        _section("Wiki Ingest")
        try:
            from agent.wiki_ingest import ingest
            ingest(all_files)
        except Exception as e:
            console.print(f"[red]Wiki ingest failed: {e}[/red]")
    else:
        console.print("[dim]No new files — skipping wiki ingest.[/dim]")

    # 4) Log
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    if added:
        msg = f"## [{ts}] add_ticker | {ticker} | added; backfilled {start}→{end}; {len(all_files)} files"
    else:
        msg = f"## [{ts}] add_ticker | {ticker} | already present; refresh: {len(all_files)} files"
    _append_log(msg)
    console.print(f"\n[bold green]Done[/bold green] — logged: {msg}")


if __name__ == "__main__":
    main()
