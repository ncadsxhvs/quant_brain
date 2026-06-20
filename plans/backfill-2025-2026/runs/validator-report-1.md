# Validator Report — iteration 1

Date: 2026-06-20
Graded against: acceptance.md (A–J), contract-prices.md

## Results

| # | Criterion | Result |
|---|-----------|--------|
| A | File presence (22/22) | PASS — all 22 `*_prices_2025-01-01_2026-06-19.json` present |
| B | Trading-day count | PASS — every file 366 days, `trading_days == len(days)`; GSPC & MSFT exactly 366 |
| C | Date bounds | PASS — every file first `2025-01-02`, last `2026-06-18` |
| D | No large gaps | PASS — max calendar gap = 4 days across all files; zero gaps >4 (well within the 6-day bar) |
| E | Schema conformance | PASS — top keys `{ticker,start,end,trading_days,days}`; bar keys `{date,open,high,low,close,volume}`; numeric OHLC, int/null volume |
| F | OHLC sanity | PASS — high≥low, open & close within [low,high] for all bars; no null OHLC |
| G | Idempotency under re-run | PASS — re-run logged `already exists — skipping` ×22, file mtimes unchanged |
| H | Scope containment | PASS — `git status` shows only `raw/backfill/*`, `config/config.yaml` (opt-in), and `plans/...`; no `wiki/`, `raw/news|filings|calendar|earnings/` changes; no `*_earnings_history.json` |
| I | Config update matches opt-in | PASS — opt_in=true; `config/config.yaml` watchlist now contains all 22 symbols, YAML parses, comments preserved |
| J | No partial/empty artifacts | PASS — no zero-byte files, no empty `days[]`, all JSON parse cleanly |

## Validator output

`validate.py` printed `VERDICT: PASS`. Per-file table: all 22 rows 366 days,
2025-01-02 → 2026-06-18, maxgap 4, status PASS.

## Three things I did not test
1. Numerical correctness of prices vs. an independent market-data source (only
   schema + internal sanity bounds were checked).
2. Cross-consistency of `auto_adjust` split/dividend adjustments between the dual
   GOOG/GOOGL classes.
3. Behavior for a hypothetical short-history constituent (<360 days) — none exist in
   this universe, but criterion B would wrongly FAIL such a ticker if added later.

VERDICT: PASS
