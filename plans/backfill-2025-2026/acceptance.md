---
artifact: validator-contract
run: backfill-2025-2026
created: 2026-06-20
protocol: harness-design (hard-threshold grading)
---

# Acceptance Criteria — Validator Contract

The **validator** grades the run against these criteria using *actual file
inspection*, not the executor's say-so. Every criterion is a **binary hard
threshold**. Any single FAIL means the whole slice FAILs and the executor gets
specific feedback. The validator's report MUST end with exactly one line:

```
VERDICT: PASS
```

or

```
VERDICT: FAIL
```

so the Ralph loop can parse it mechanically.

Adversarial stance (per harness-design): *you are an adversarial QA reviewer; your
job is to find reasons this backfill is not complete, not to validate it.* Assume a
ticker was silently skipped or a file truncated until you have checked every one.

## Universe under test (22 symbols)

`^GSPC, MSFT, AAPL, NVDA, AMZN, GOOGL, GOOG, META, BRK-B, LLY, TSLA, AVGO, JPM, V,
UNH, WMT, XOM, MA, JNJ, PG, HD, ORCL`

Expected filenames: `raw/backfill/<safe>_prices_2025-01-01_2026-06-19.json` where
`<safe> = symbol.lstrip("^")` (so `^GSPC` → `GSPC`, `BRK-B` → `BRK-B`).

## Hard thresholds

| # | Criterion | Pass bar |
|---|-----------|----------|
| A | **File presence** | All **22** expected `*_prices_2025-01-01_2026-06-19.json` files exist in `raw/backfill/`. Zero missing. |
| B | **Trading-day count** | For each file, `trading_days == len(days)` AND `len(days)` in **[360, 372]**. `GSPC` and `MSFT` must equal **366** exactly (regression guard against the two pre-existing files). |
| C | **Date bounds** | For each file, `days[0].date == "2025-01-02"` and `days[-1].date == "2026-06-18"`. |
| D | **No large gaps** | Within each file, no two consecutive `date`s are more than **6 calendar days** apart. Gaps of 4–6 days are allowed only across known US market holiday weeks (Thanksgiving, Christmas/New Year, July 4th); any gap >6 days is an automatic FAIL. Validator lists every gap >4 days for the record. |
| E | **Schema conformance** | Top-level keys exactly `{ticker, start, end, trading_days, days}` with `start=="2025-01-01"`, `end=="2026-06-19"`. Each `days[i]` has exactly keys `{date, open, high, low, close, volume}`. `open/high/low/close` are numbers; `volume` is an int or null. Matches the existing `MSFT`/`GSPC` files byte-for-structure. |
| F | **OHLC sanity** | For every bar: `high >= low`; `low <= open <= high`; `low <= close <= high` (allow 1e-6 float tolerance). No `null` in OHLC. |
| G | **Idempotency under re-run** | Re-running the executor command a second time writes **zero** new/changed files: stdout shows `already exists — skipping` for all 22, and file mtimes are unchanged. |
| H | **Scope containment** | No files created or modified outside `raw/backfill/`. Specifically: no new files under `wiki/`, `raw/news/`, `raw/filings/`, `raw/calendar/`, `raw/earnings/`; no `*_earnings_history.json` produced; `wiki/log.md` and `wiki/index.md` untouched by this run. |
| I | **Config update matches opt-in** | Read the opt-in flag from `runs/progress.md`. If **opted in**: `config/config.yaml` → `watchlist` contains all 22 symbols (and YAML still parses, comments preserved). If **opted out**: `config/config.yaml` is byte-identical to its pre-run state. |
| J | **No partial/empty artifacts** | No zero-byte files; no file with `days: []`; no JSON parse errors across all 22 files. |

## Verification recipe (validator runs this, read-only)

```bash
cd /Users/jc_clawbot/git/quant_brain
python3 plans/backfill-2025-2026/validate.py   # see executor-brief.md for the script
```

If `validate.py` does not yet exist, the validator may inline the equivalent checks
(glob the 22 files, `json.load` each, assert A–J). The script MUST print a per-file
table and a final `VERDICT: PASS|FAIL` line.

## "Three things I did not test" (required footer)

Per harness-design, after grading the validator lists at least three things it did
**not** verify (default assumption: the executor stubbed something). Seed list:

1. Numerical correctness of prices vs. an independent source (we check schema/sanity
   bounds, not whether `AAPL` close on 2025-03-14 is the true market close).
2. Whether `auto_adjust` split/dividend adjustments are internally consistent across
   the dual GOOG/GOOGL classes.
3. Behavior if a brand-new constituent had < 360 trading days of history (none in
   this universe should, but the bound in B would wrongly FAIL such a ticker).
