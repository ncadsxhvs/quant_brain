# Sprint Contract — prices slice

iteration: 1
opt_in: true (config/config.yaml watchlist updated to 22 symbols)

## What this iteration produces
One JSON file per symbol in `raw/backfill/<safe>_prices_2025-01-01_2026-06-19.json`
for all 22 symbols:
^GSPC, MSFT (pre-existing, skipped) + AAPL, NVDA, AMZN, GOOGL, GOOG, META, BRK-B,
LLY, TSLA, AVGO, JPM, V, UNH, WMT, XOM, MA, JNJ, PG, HD, ORCL (20 new).

## How the validator grades it
acceptance.md criteria A-J, via `plans/backfill-2025-2026/validate.py` (read-only)
plus a `git status` scope check (H). PASS requires `VERDICT: PASS`.
