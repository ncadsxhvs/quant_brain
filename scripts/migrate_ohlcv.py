"""One-shot migration: consolidate raw/historicals/ and raw/backfill/ into raw/ohlcv/.

- Reads every ticker file in raw/historicals/ (Robinhood-style schema) and
  raw/backfill/*_prices_*.json (yfinance-style).
- Normalizes to a unified schema: {ticker, source, interval, bars: [...]}.
- Merges per ticker, deduplicates by date, sorts ascending.
- Writes raw/ohlcv/<TICKER>.json.
- Moves raw/backfill/*_earnings_history.json into raw/earnings_history/.
- Removes the now-empty raw/historicals/ and raw/backfill/ directories.

Run once. Re-running is safe (idempotent).

Usage:
  python scripts/migrate_ohlcv.py
  python scripts/migrate_ohlcv.py --dry-run
"""

import json
import shutil
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
RAW = ROOT / "raw"
HISTORICALS = RAW / "historicals"
BACKFILL = RAW / "backfill"
OHLCV = RAW / "ohlcv"
EARNINGS_HIST = RAW / "earnings_history"

console = Console()


def _to_float(v) -> float | None:
    try:
        return None if v is None else round(float(v), 4)
    except Exception:
        return None


def _to_int(v) -> int | None:
    try:
        return None if v is None else int(v)
    except Exception:
        return None


def _normalize_robinhood(path: Path) -> tuple[str, list[dict]]:
    """raw/historicals/<TICKER>.json — Robinhood-style schema."""
    data = json.loads(path.read_text())
    ticker = (data.get("symbol") or path.stem).upper()
    bars = []
    for bar in data.get("bars", []):
        ds = (bar.get("begins_at") or "")[:10]
        if not ds:
            continue
        bars.append({
            "date": ds,
            "open": _to_float(bar.get("open_price")),
            "high": _to_float(bar.get("high_price")),
            "low": _to_float(bar.get("low_price")),
            "close": _to_float(bar.get("close_price")),
            "volume": _to_int(bar.get("volume")),
        })
    return ticker, bars


def _normalize_backfill(path: Path) -> tuple[str, list[dict]]:
    """raw/backfill/<TICKER>_prices_<start>_<end>.json — yfinance-style schema."""
    data = json.loads(path.read_text())
    ticker = (data.get("ticker") or path.stem.split("_")[0]).upper()
    bars = []
    for day in data.get("days", []):
        ds = day.get("date")
        if not ds:
            continue
        bars.append({
            "date": ds,
            "open": _to_float(day.get("open")),
            "high": _to_float(day.get("high")),
            "low": _to_float(day.get("low")),
            "close": _to_float(day.get("close")),
            "volume": _to_int(day.get("volume")),
        })
    return ticker, bars


def _load_existing_ohlcv(ticker: str) -> list[dict]:
    p = OHLCV / f"{ticker}.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text()).get("bars", [])
    except Exception:
        return []


def _merge(*sources: list[dict]) -> list[dict]:
    by_date: dict[str, dict] = {}
    for src in sources:
        for b in src:
            existing = by_date.get(b["date"])
            # Prefer richer entries (with non-None close)
            if existing is None or (existing.get("close") is None and b.get("close") is not None):
                by_date[b["date"]] = b
    return sorted(by_date.values(), key=lambda b: b["date"])


@click.command()
@click.option("--dry-run", is_flag=True, help="Report planned actions without writing.")
def main(dry_run: bool):
    console.print(Rule("[bold green]migrate_ohlcv[/bold green]"))
    if dry_run:
        console.print("  [yellow]Dry run — no files will be written or deleted[/yellow]")

    sources: dict[str, list[list[dict]]] = {}

    # 1) raw/historicals/
    if HISTORICALS.exists():
        for p in sorted(HISTORICALS.glob("*.json")):
            try:
                ticker, bars = _normalize_robinhood(p)
                sources.setdefault(ticker, []).append(bars)
                console.print(f"  [cyan]hist[/cyan]   {ticker:<8} {len(bars):>5} bars  ← {p.name}")
            except Exception as e:
                console.print(f"[yellow]skip {p.name}: {e}[/yellow]")

    # 2) raw/backfill/*_prices_*.json
    if BACKFILL.exists():
        for p in sorted(BACKFILL.glob("*_prices_*.json")):
            try:
                ticker, bars = _normalize_backfill(p)
                sources.setdefault(ticker, []).append(bars)
                console.print(f"  [cyan]back[/cyan]   {ticker:<8} {len(bars):>5} bars  ← {p.name}")
            except Exception as e:
                console.print(f"[yellow]skip {p.name}: {e}[/yellow]")

    if not sources:
        console.print("[dim]No source files found — nothing to migrate.[/dim]")

    # 3) merge per ticker and write
    if not dry_run and sources:
        OHLCV.mkdir(parents=True, exist_ok=True)
    console.print(Rule("merge"))
    for ticker, bar_lists in sorted(sources.items()):
        merged = _merge(_load_existing_ohlcv(ticker), *bar_lists)
        out_path = OHLCV / f"{ticker}.json"
        payload = {
            "ticker": ticker,
            "source": "merged",
            "interval": "day",
            "bars": merged,
        }
        if not dry_run:
            out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        console.print(f"  [green]{ticker:<8}[/green] {len(merged):>5} bars  → raw/ohlcv/{ticker}.json")

    # 4) move backfill/*_earnings_history.json → earnings_history/<TICKER>.json
    if BACKFILL.exists():
        moved = 0
        for p in sorted(BACKFILL.glob("*_earnings_history.json")):
            ticker = p.stem.split("_earnings_history")[0].upper()
            target = EARNINGS_HIST / f"{ticker}.json"
            console.print(f"  [cyan]earn[/cyan]   {ticker:<8}  ← {p.name}")
            if not dry_run:
                EARNINGS_HIST.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(target))
            moved += 1
        if moved:
            console.print(f"  → raw/earnings_history/ ({moved} files)")

    # 5) remove the now-redundant source dirs (their data is in raw/ohlcv/ and raw/earnings_history/)
    for d in (HISTORICALS, BACKFILL):
        if not d.exists():
            continue
        console.print(f"  removing {d.relative_to(ROOT)}/")
        if not dry_run:
            shutil.rmtree(d)

    console.print(Rule("[bold green]done[/bold green]"))


if __name__ == "__main__":
    main()
