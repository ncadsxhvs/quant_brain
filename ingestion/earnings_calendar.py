"""Fetch upcoming earnings dates and dividend events for watchlist."""

import json
from datetime import date
from pathlib import Path

import yfinance as yf
import yaml
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent
RAW_CALENDAR = ROOT / "raw" / "calendar"
RAW_EARNINGS_HIST = ROOT / "raw" / "earnings_history"


def load_watchlist() -> list[str]:
    with open(ROOT / "config" / "config.yaml") as f:
        return yaml.safe_load(f)["watchlist"]


def _safe_date(val) -> str | None:
    if val is None:
        return None
    # yfinance may return a list of timestamps; take the first
    if isinstance(val, (list, tuple)):
        val = val[0] if val else None
    if val is None:
        return None
    try:
        # Handle pandas Timestamp or datetime
        if hasattr(val, "strftime"):
            return val.strftime("%Y-%m-%d")
        return str(val)[:10]
    except Exception:
        return None


def _safe_float(val) -> float | None:
    try:
        if val is None or (isinstance(val, float) and val != val):
            return None
        return float(val)
    except Exception:
        return None


def _fetch_calendar(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    cal = t.calendar or {}
    info = t.info or {}

    # Calendar may be a dict or DataFrame
    if hasattr(cal, "to_dict"):
        cal = cal.to_dict()

    result = {
        "ticker": ticker,
        "earnings_date": _safe_date(
            cal.get("Earnings Date") or info.get("earningsTimestamp")
        ),
        "eps_estimate": _safe_float(cal.get("EPS Estimate")),
        "revenue_estimate": _safe_float(cal.get("Revenue Estimate")),
        "ex_dividend_date": _safe_date(info.get("exDividendDate")),
        "dividend_rate": _safe_float(info.get("dividendRate")),
        "dividend_yield": _safe_float(info.get("dividendYield")),
    }
    return result


def fetch(dry_run: bool = False, tickers: list[str] | None = None) -> list[Path]:
    watchlist = tickers if tickers is not None else load_watchlist()
    today = date.today().isoformat()
    events: list[dict] = []

    for ticker in watchlist:
        # Indices (^GSPC etc.) have no earnings calendar — skip silently
        if ticker.startswith("^"):
            continue
        try:
            cal = _fetch_calendar(ticker)
            events.append(cal)
            if cal["earnings_date"]:
                console.print(
                    f"  [cyan]{ticker}[/cyan] earnings: {cal['earnings_date']} "
                    f"EPS est: {cal['eps_estimate']}"
                )
        except Exception as e:
            console.print(f"[yellow]Calendar error {ticker}: {e}[/yellow]")

    filepath = RAW_CALENDAR / f"{today}_earnings.json"
    if not dry_run:
        RAW_CALENDAR.mkdir(parents=True, exist_ok=True)
        filepath.write_text(json.dumps(events, indent=2), encoding="utf-8")

    return [filepath] if events else []


def fetch_historical(
    start_date: str,
    end_date: str,
    dry_run: bool = False,
    tickers: list[str] | None = None,
) -> list[Path]:
    """Fetch past earnings results (actual vs estimate EPS) for stock tickers.

    Uses yf.Ticker.earnings_dates which returns a DataFrame of historical and
    upcoming earnings dates. Filters to the requested date range and saves
    one file per ticker to raw/backfill/.
    """
    watchlist = tickers if tickers is not None else load_watchlist()
    RAW_EARNINGS_HIST.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    for ticker in watchlist:
        if ticker.startswith("^"):
            continue  # Indices have no earnings

        filepath = RAW_EARNINGS_HIST / f"{ticker}.json"
        if filepath.exists():
            console.print(f"  [dim]{ticker} earnings history already exists — skipping[/dim]")
            saved.append(filepath)
            continue

        try:
            t = yf.Ticker(ticker)
            df = t.earnings_dates
        except Exception as e:
            console.print(f"[yellow]Earnings history error {ticker}: {e}[/yellow]")
            continue

        if df is None or df.empty:
            console.print(f"[yellow]{ticker}: no earnings_dates data[/yellow]")
            continue

        records = []
        for ts, row in df.iterrows():
            ds = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
            if ds < start_date or ds > end_date:
                continue
            eps_est = _safe_float(row.get("EPS Estimate"))
            reported = _safe_float(row.get("Reported EPS"))
            # Only include rows where we have at least one value
            if eps_est is None and reported is None:
                continue
            records.append({
                "date": ds,
                "eps_estimate": eps_est,
                "reported_eps": reported,
                "surprise_pct": _safe_float(row.get("Surprise(%)")),
            })

        if not records:
            console.print(f"[yellow]{ticker}: no earnings in {start_date}–{end_date}[/yellow]")
            continue

        payload = {"ticker": ticker, "start": start_date, "end": end_date, "earnings": records}

        if not dry_run:
            filepath.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        saved.append(filepath)
        console.print(
            f"  [green]{ticker}[/green] {len(records)} earnings events "
            f"({start_date} → {end_date})"
        )

    return saved
