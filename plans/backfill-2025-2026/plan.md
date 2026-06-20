---
artifact: planner-output
run: backfill-2025-2026
created: 2026-06-20
protocol: harness-design (planner → executor → validator, Ralph loop)
---

# Plan — Market-Data Backfill 2025-01-01 → 2026-06-19

This is the **planner** output. It is the single source of truth for the run. Per
harness-design rules, the planner runs **once** — if this spec is wrong, restart
the whole run with a better prompt; do **not** re-plan inside the Ralph loop.

## Goal

Backfill daily OHLCV price history for the full target universe from
**2025-01-01 through 2026-06-19** (yfinance `end` is exclusive → last bar is
**2026-06-18**), landing one JSON file per ticker in `raw/backfill/`, matching the
exact schema of the files already there. The run is resume-safe and idempotent.

## Scope

- **In scope:** Daily market-data price history (OHLCV) via `yfinance`, written to
  `raw/backfill/<safe_ticker>_prices_2025-01-01_2026-06-19.json`.
- **One shot, no per-day cap.** Let yfinance's natural throttling pace the run.
- **Idempotent / resume-safe.** Skip any ticker whose target file already exists
  (this is already implemented in `ingestion/market_data.py::fetch_historical`).
- **Optional, explicit watchlist update** to `config/config.yaml` (see below).

## Ticker Universe (snapshot 2026-06-20)

Existing watchlist + top-20 S&P 500 constituents by market cap as of the snapshot
date. MSFT is deduped (it is both an existing entry and a top-20 name). `BRK.B`
**must** use the yfinance symbol `BRK-B` (dash, not dot). Both Alphabet share
classes (GOOGL voting, GOOG non-voting) are included as distinct symbols.

**Total: 22 symbols** (2 existing + 20 new).

| # | Symbol | Note |
|---|--------|------|
| — | `^GSPC` | existing — S&P 500 index |
| — | `MSFT`  | existing — also a top-20 name (deduped) |
| 1 | `AAPL`  | new |
| 2 | `NVDA`  | new |
| 3 | `AMZN`  | new |
| 4 | `GOOGL` | new — Alphabet Class A (voting) |
| 5 | `GOOG`  | new — Alphabet Class C (non-voting) |
| 6 | `META`  | new |
| 7 | `BRK-B` | new — Berkshire Hathaway Class B (yfinance symbol uses `-`) |
| 8 | `LLY`   | new |
| 9 | `TSLA`  | new |
| 10 | `AVGO` | new |
| 11 | `JPM`  | new |
| 12 | `V`    | new |
| 13 | `UNH`  | new |
| 14 | `WMT`  | new |
| 15 | `XOM`  | new |
| 16 | `MA`   | new |
| 17 | `JNJ`  | new |
| 18 | `PG`   | new |
| 19 | `HD`   | new |
| 20 | `ORCL` | new |

> Snapshot date **2026-06-20** is recorded so the list is reproducible. The exact
> top-20-by-market-cap membership drifts over time; this frozen list is the
> contract for this run.

## Data-Source Notes

- Source: **yfinance only.** No news, no EDGAR filings, no earnings calendar in
  this backfill (explicitly out of scope — see below).
- Fetch path: `ingestion/market_data.py::fetch_historical(start, end)`, which calls
  `yf.download(ticker, start, end, auto_adjust=True, progress=False)` per ticker,
  flattens any MultiIndex columns, rounds OHLC to 4 dp, and casts volume to int.
- The universe is read from `config/config.yaml` → `watchlist`. The executor must
  therefore either (a) apply the optional watchlist update first, or (b) pass an
  override list. See executor-brief.md for the exact mechanism.
- **End date must be passed explicitly as `2026-06-19`** so the output filenames
  match the two files already on disk (`*_2025-01-01_2026-06-19.json`) and the
  dedup/skip logic engages. Relying on the `--end` default (`date.today()` =
  `2026-06-20`) would produce differently-named files and re-fetch everything.

## File Layout

```
raw/backfill/
├── GSPC_prices_2025-01-01_2026-06-19.json     # exists (reuse, skip)
├── MSFT_prices_2025-01-01_2026-06-19.json     # exists (reuse, skip)
├── AAPL_prices_2025-01-01_2026-06-19.json     # new
├── NVDA_prices_2025-01-01_2026-06-19.json     # new
│   ... (one per symbol; ^GSPC → GSPC, BRK-B → BRK-B) ...
└── ORCL_prices_2025-01-01_2026-06-19.json     # new
```

Filename rule (already implemented): `safe_ticker = ticker.lstrip("^")`, then
`f"{safe_ticker}_prices_{start}_{end}.json"`. So `^GSPC` → `GSPC_...`, `BRK-B`
keeps its dash (filename-safe).

**Per-file schema** (must match existing files exactly):

```json
{
  "ticker": "MSFT",
  "start": "2025-01-01",
  "end": "2026-06-19",
  "trading_days": 366,
  "days": [
    {"date": "2025-01-02", "open": 420.5412, "high": 421.0748,
     "low": 409.9864, "close": 413.6726, "volume": 16896500}
  ]
}
```

Expected: `trading_days == len(days) ≈ 366`, first bar `2025-01-02`, last bar
`2026-06-18`.

## Dedup / Idempotency Strategy

- `fetch_historical` already short-circuits per ticker: if the target file exists,
  it logs `"… already exists — skipping"` and moves on. No network call, no write.
- Resume after interruption: just re-run the same command — completed tickers are
  skipped, only missing ones fetch.
- Re-running a fully-complete run is a no-op (zero writes). The validator asserts
  this (see acceptance.md, "Idempotency under re-run").

## Watchlist-Config Update (OPTIONAL — user opts in)

Adding the 20 new symbols to `config/config.yaml` → `watchlist` is the simplest way
to make the universe visible to `fetch_historical` (and to all downstream daily
ingestion). Because it changes daily behavior beyond this backfill, it is
**explicit and optional**:

- **Opt in:** executor appends the 20 new symbols (keeping `^GSPC` and `MSFT`),
  preserving YAML structure and comments, then runs the backfill against the full
  22-symbol watchlist.
- **Opt out:** executor leaves `config/config.yaml` untouched and instead drives
  the backfill with a transient/override universe (see executor-brief.md, "Option
  B — no config change"), so daily ingestion is not silently widened to 22 names.

The opt-in choice is recorded in `runs/progress.md` so the validator checks the
matching condition (config changed iff opted in).

## Risks

- **`BRK.B` vs `BRK-B`:** wrong symbol → empty download. Mitigated by fixing the
  symbol to `BRK-B` in the universe above.
- **End-date drift:** using the `date.today()` default would mis-name files and
  defeat dedup. Mitigated by passing `--end 2026-06-19` explicitly.
- **yfinance rate-limiting / transient empties:** a ticker may return empty on a
  throttled call. `fetch_historical` logs and continues rather than crashing, so a
  one-shot run can leave gaps. Mitigated by the Ralph loop: validator flags missing
  / short files, executor re-runs (skips good files, retries only the missing ones).
- **Dual share classes (GOOG/GOOGL):** intentional, not a duplication bug; both are
  distinct symbols and both must be present.
- **Widening daily ingestion unintentionally:** mitigated by making the config
  update explicit/optional.
- **Auto-adjust:** `auto_adjust=True` means OHLC are split/dividend-adjusted —
  consistent with the existing two files, so no mismatch.

## Out of Scope (explicit non-goals)

- News ingestion (`raw/news/`), SEC/EDGAR filings (`raw/filings/`), earnings
  calendar (`raw/calendar/`), and earnings history files.
- Wiki ingestion — **do not** run `agent.wiki_ingest`; no edits to `wiki/`.
- Intraday / sub-daily bars; only daily OHLCV.
- Any modification of files under `raw/` other than creating new
  `raw/backfill/*_prices_2025-01-01_2026-06-19.json` files (`raw/` is immutable).
- Backfilling before 2025-01-01.

## Handoff

This plan is the contract. The executor implements against it (executor-brief.md);
the validator grades against the hard thresholds (acceptance.md). The
executor/validator pair iterates under a Ralph loop until the validator emits
`VERDICT: PASS` or a stop condition fires. See README.md to kick it off.
