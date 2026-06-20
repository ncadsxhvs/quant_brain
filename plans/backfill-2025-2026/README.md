# Backfill 2025-01-01 → 2026-06-19 — Planner / Executor / Validator Run

This directory follows the **harness-design** skill's planner → executor → validator
protocol with file-based handoffs, hard-threshold acceptance, and a Ralph loop
around the executor/validator pair. It plans (does **not** execute) a market-data-only
backfill of daily OHLCV history for a 22-symbol universe into `raw/backfill/`.

## Files

| File | Role | Contents |
|------|------|----------|
| `plan.md` | **Planner** (runs once) | Goal, scope, 22-symbol universe w/ snapshot date, data-source notes, file layout, dedup strategy, optional config update, risks, out-of-scope. The contract. |
| `acceptance.md` | **Validator** contract | Hard-threshold criteria A–J; emits `VERDICT: PASS\|FAIL`. |
| `executor-brief.md` | **Executor** | Exact commands per iteration, opt-in/opt-out config handling, progress logging, handoff. |
| `runs/` | Handoff dir | `contract-prices.md`, `progress.md`, `validator-report-<N>.md` (created at run time). |

## What it will do (once executed)

- Fetch daily OHLCV via **yfinance only** for: `^GSPC, MSFT` (existing) + top-20
  S&P 500 by market cap snapshot **2026-06-20** (`AAPL, NVDA, AMZN, GOOGL, GOOG,
  META, BRK-B, LLY, TSLA, AVGO, JPM, V, UNH, WMT, XOM, MA, JNJ, PG, HD, ORCL`).
- Range **2025-01-01 → 2026-06-19** (last bar 2026-06-18, ~366 trading days).
- One file per ticker in `raw/backfill/`, schema-identical to existing files.
- Idempotent / resume-safe (existing files skipped, re-run = no-op).
- **No** news, EDGAR filings, earnings, or wiki ingest. **No** writes outside
  `raw/backfill/` (and `config/config.yaml` only if you opt in).

## How to kick it off

1. **Decide the optional watchlist update.** Opt **in** → executor adds the 20 new
   symbols to `config/config.yaml` (also widens daily ingestion). Opt **out** →
   config untouched, backfill driven by a transient override. See
   `executor-brief.md` Step 3.

2. **Run the executor pass** (market-data-only; from repo root):

   ```bash
   cd /Users/jc_clawbot/git/quant_brain
   .venv/bin/python - <<'PY'
   from ingestion import market_data
   files = market_data.fetch_historical("2025-01-01", "2026-06-19")
   print(f"{len(files)} price file(s) touched")
   PY
   ```

   (Opt-out variant patches `load_watchlist` — see `executor-brief.md`.)

3. **Run the validator pass** — grade against `acceptance.md` (A–J), write
   `runs/validator-report-<N>.md` ending in `VERDICT: PASS|FAIL`. Optionally via
   `plans/backfill-2025-2026/validate.py` (read-only).

4. **Ralph loop:** while `VERDICT: FAIL`, re-run executor (it skips good files,
   retries only missing/short ones), then re-validate. Stop on:
   - `VERDICT: PASS`, or
   - iteration cap (default **5** — this is a data fetch, not a feature build), or
   - **stuck detection** (same missing tickers two iterations running → escalate;
     likely a delisted/renamed symbol or persistent yfinance throttle), or
   - wall-clock cap (~30 min).

5. On PASS, write `runs/final-report.md` (files written, iterations, any gaps noted).

## Notes

- **Planner runs once.** If the universe or range is wrong, fix `plan.md`'s inputs
  and restart — do not re-plan inside the loop.
- `BRK.B` is fetched as **`BRK-B`** (yfinance symbol).
- `--end` is pinned to **2026-06-19** so filenames match existing files and dedup
  engages; do not rely on the `date.today()` default.
