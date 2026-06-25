"""Fetch daily market data snapshots and OHLCV bars for watchlist via yfinance.

OHLCV bars are accumulated per ticker in raw/ohlcv/<TICKER>.json. Both
historical backfills and daily fetches merge-on-write into the same file.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import yfinance as yf
import yaml
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent
RAW_EARNINGS = ROOT / "raw" / "earnings"
RAW_OHLCV = ROOT / "raw" / "ohlcv"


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


def _ohlcv_path(ticker: str) -> Path:
    # Sanitize ticker for filename (^GSPC → GSPC)
    return RAW_OHLCV / f"{ticker.lstrip('^')}.json"


def _load_ohlcv(ticker: str) -> dict:
    path = _ohlcv_path(ticker)
    if not path.exists():
        return {"ticker": ticker, "source": "yfinance", "interval": "day", "bars": []}
    try:
        data = json.loads(path.read_text())
        data.setdefault("bars", [])
        return data
    except Exception:
        return {"ticker": ticker, "source": "yfinance", "interval": "day", "bars": []}


def _merge_bars(existing: list[dict], new_bars: list[dict]) -> list[dict]:
    """Merge by date (new wins on conflict). Returns sorted unique list."""
    by_date: dict[str, dict] = {b["date"]: b for b in existing}
    for b in new_bars:
        by_date[b["date"]] = b
    return sorted(by_date.values(), key=lambda b: b["date"])


def _save_ohlcv(ticker: str, data: dict) -> Path:
    RAW_OHLCV.mkdir(parents=True, exist_ok=True)
    path = _ohlcv_path(ticker)
    payload = {
        "ticker": ticker,
        "source": data.get("source", "yfinance"),
        "interval": data.get("interval", "day"),
        "bars": data["bars"],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def fetch(dry_run: bool = False, tickers: list[str] | None = None) -> list[Path]:
    watchlist = tickers if tickers is not None else load_watchlist()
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

    # Append latest OHLCV bars (rolling 10-day catch-up) so raw/ohlcv/ stays current
    if not dry_run and watchlist:
        try:
            today_d = date.today()
            lookback = today_d - timedelta(days=10)
            ohlcv_files = fetch_historical(
                lookback.isoformat(),
                today_d.isoformat(),
                dry_run=False,
                tickers=watchlist,
            )
            saved.extend(ohlcv_files)
        except Exception as e:
            console.print(f"[yellow]OHLCV append failed: {e}[/yellow]")

    return saved


def fetch_historical(
    start_date: str,
    end_date: str,
    dry_run: bool = False,
    tickers: list[str] | None = None,
) -> list[Path]:
    """Fetch daily OHLCV bars and merge into raw/ohlcv/<TICKER>.json.

    Re-run safe: only fetches the gap between the last known bar and end_date.
    """
    watchlist = tickers if tickers is not None else load_watchlist()
    saved: list[Path] = []

    if not dry_run:
        RAW_OHLCV.mkdir(parents=True, exist_ok=True)

    for ticker in watchlist:
        existing = _load_ohlcv(ticker)
        last_known = existing["bars"][-1]["date"] if existing["bars"] else None
        effective_start = start_date
        if last_known and last_known >= start_date:
            # Skip ahead — only fetch the gap [last_known+1, end_date]
            try:
                d = date.fromisoformat(last_known) + timedelta(days=1)
                effective_start = d.isoformat()
            except Exception:
                pass
        if effective_start > end_date:
            console.print(f"  [dim]{ticker} OHLCV up-to-date (last {last_known})[/dim]")
            saved.append(_ohlcv_path(ticker))
            continue

        try:
            df = yf.download(ticker, start=effective_start, end=end_date,
                             auto_adjust=True, progress=False)
        except Exception as e:
            console.print(f"[yellow]OHLCV download error {ticker}: {e}[/yellow]")
            continue

        if df.empty:
            console.print(f"[dim]{ticker}: no new bars ({effective_start}→{end_date})[/dim]")
            saved.append(_ohlcv_path(ticker))
            continue

        if hasattr(df.columns, "levels"):
            df.columns = [col[0] if isinstance(col, tuple) else col for col in df.columns]

        new_bars = []
        for ts, row in df.iterrows():
            new_bars.append({
                "date": ts.strftime("%Y-%m-%d"),
                "open": round(float(row["Open"]), 4),
                "high": round(float(row["High"]), 4),
                "low": round(float(row["Low"]), 4),
                "close": round(float(row["Close"]), 4),
                "volume": int(row["Volume"]) if row["Volume"] == row["Volume"] else None,
            })

        merged = _merge_bars(existing["bars"], new_bars)
        added = len(merged) - len(existing["bars"])
        existing["bars"] = merged

        if dry_run:
            console.print(f"  [green]{ticker}[/green] +{added} bars "
                          f"({effective_start}→{end_date}, total {len(merged)})")
            saved.append(_ohlcv_path(ticker))
            continue

        path = _save_ohlcv(ticker, existing)
        console.print(f"  [green]{ticker}[/green] +{added} bars "
                      f"({effective_start}→{end_date}, total {len(merged)})")
        saved.append(path)

    return saved
