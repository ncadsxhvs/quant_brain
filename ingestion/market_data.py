"""Fetch daily market data snapshots for watchlist via yfinance."""

import json
from datetime import date
from pathlib import Path

import yfinance as yf
import yaml
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent
RAW_EARNINGS = ROOT / "raw" / "earnings"
RAW_BACKFILL = ROOT / "raw" / "backfill"


def load_watchlist() -> list[str]:
    with open(ROOT / "config" / "config.yaml") as f:
        return yaml.safe_load(f)["watchlist"]


def _safe(value):
    """Convert yfinance values that may be non-JSON-serializable."""
    try:
        if value is None or (isinstance(value, float) and value != value):
            return None
        return float(value) if isinstance(value, (int, float)) else str(value)
    except Exception:
        return None


def _fetch_ticker(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    info = t.info

    return {
        "ticker": ticker,
        "date": date.today().isoformat(),
        "price": _safe(info.get("currentPrice") or info.get("regularMarketPrice")),
        "market_cap": _safe(info.get("marketCap")),
        "52w_high": _safe(info.get("fiftyTwoWeekHigh")),
        "52w_low": _safe(info.get("fiftyTwoWeekLow")),
        "pe_ttm": _safe(info.get("trailingPE")),
        "pe_forward": _safe(info.get("forwardPE")),
        "ps_ratio": _safe(info.get("priceToSalesTrailing12Months")),
        "ev_ebitda": _safe(info.get("enterpriseToEbitda")),
        "revenue_growth": _safe(info.get("revenueGrowth")),
        "earnings_growth": _safe(info.get("earningsGrowth")),
        "profit_margin": _safe(info.get("profitMargins")),
        "analyst_mean_target": _safe(info.get("targetMeanPrice")),
        "analyst_high_target": _safe(info.get("targetHighPrice")),
        "analyst_low_target": _safe(info.get("targetLowPrice")),
        "analyst_recommendation": info.get("recommendationKey"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "name": info.get("longName") or info.get("shortName"),
    }


def fetch(dry_run: bool = False) -> list[Path]:
    watchlist = load_watchlist()
    today = date.today().isoformat()
    out_dir = RAW_EARNINGS / today
    saved: list[Path] = []

    for ticker in watchlist:
        try:
            data = _fetch_ticker(ticker)
        except Exception as e:
            console.print(f"[yellow]Market data error {ticker}: {e}[/yellow]")
            continue

        filepath = out_dir / f"{ticker}_data.json"
        if not dry_run:
            out_dir.mkdir(parents=True, exist_ok=True)
            filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")

        saved.append(filepath)
        console.print(
            f"  [green]{ticker}[/green] ${data['price']} "
            f"P/E={data['pe_forward']} target=${data['analyst_mean_target']}"
        )

    return saved


def fetch_historical(start_date: str, end_date: str, dry_run: bool = False) -> list[Path]:
    """Fetch daily OHLCV history for the full watchlist using yf.download().

    Writes one JSON file per ticker to raw/backfill/.
    Skips a ticker if the file already exists (re-run safe).
    """
    watchlist = load_watchlist()
    saved: list[Path] = []

    RAW_BACKFILL.mkdir(parents=True, exist_ok=True)

    for ticker in watchlist:
        # Sanitize ticker for filename (^GSPC → GSPC)
        safe_ticker = ticker.lstrip("^")
        filepath = RAW_BACKFILL / f"{safe_ticker}_prices_{start_date}_{end_date}.json"

        if filepath.exists():
            console.print(f"  [dim]{ticker} price history already exists — skipping[/dim]")
            saved.append(filepath)
            continue

        try:
            df = yf.download(ticker, start=start_date, end=end_date, auto_adjust=True, progress=False)
        except Exception as e:
            console.print(f"[yellow]Historical download error {ticker}: {e}[/yellow]")
            continue

        if df.empty:
            console.print(f"[yellow]{ticker}: no data returned for {start_date}–{end_date}[/yellow]")
            continue

        # Flatten MultiIndex columns that yfinance sometimes returns for a single ticker
        if hasattr(df.columns, "levels"):
            df.columns = [col[0] if isinstance(col, tuple) else col for col in df.columns]

        days = []
        for ts, row in df.iterrows():
            days.append({
                "date": ts.strftime("%Y-%m-%d"),
                "open": round(float(row["Open"]), 4),
                "high": round(float(row["High"]), 4),
                "low": round(float(row["Low"]), 4),
                "close": round(float(row["Close"]), 4),
                "volume": int(row["Volume"]) if row["Volume"] == row["Volume"] else None,
            })

        payload = {
            "ticker": ticker,
            "start": start_date,
            "end": end_date,
            "trading_days": len(days),
            "days": days,
        }

        if not dry_run:
            filepath.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        saved.append(filepath)
        console.print(
            f"  [green]{ticker}[/green] {len(days)} trading days "
            f"({start_date} → {end_date})"
        )

    return saved
