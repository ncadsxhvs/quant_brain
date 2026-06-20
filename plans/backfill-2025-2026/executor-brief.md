---
artifact: executor-brief
run: backfill-2025-2026
created: 2026-06-20
protocol: harness-design (generator role)
---

# Executor Brief

You are the **executor** (the "generator" in harness-design terms). You implement
plan.md and hand off to the validator. You do **not** decide the run is done — only
the validator does, against acceptance.md. Work is market-data-only; touch nothing
outside `raw/backfill/` (and, if opted in, `config/config.yaml`).

## Per-iteration job

Each Ralph-loop iteration:

1. **Read** `plan.md`, `acceptance.md`, and the latest
   `runs/validator-report-*.md` (if any). On iteration > 1, fix exactly what the
   validator flagged — nothing else.
2. **Sprint contract:** before fetching, (re)write `runs/contract-prices.md` stating
   what this iteration will produce (which symbols still missing) and that the
   validator will grade A–J in acceptance.md. On iteration 1 this is the full 22.
3. **Ensure the universe is reachable** (one of the two options below).
4. **Run the backfill** (market data only).
5. **Self-check** (cheap, non-authoritative — see checklist).
6. **Log progress** to `runs/progress.md` and hand off to the validator.

## Step 3 — make the 22-symbol universe reachable

`fetch_historical` reads `config/config.yaml` → `watchlist`. Pick per the user's
opt-in choice and record the choice in `runs/progress.md`.

### Option A — opt IN to the config update (default if user said "update watchlist")

Edit `config/config.yaml` so `watchlist` is exactly (preserve the file's comments
and the `news_aliases`/`schedule`/`ingestion`/`wiki` blocks):

```yaml
watchlist:
  - "^GSPC"
  - MSFT
  - AAPL
  - NVDA
  - AMZN
  - GOOGL
  - GOOG
  - META
  - BRK-B
  - LLY
  - TSLA
  - AVGO
  - JPM
  - V
  - UNH
  - WMT
  - XOM
  - MA
  - JNJ
  - PG
  - HD
  - ORCL
```

Record in `runs/progress.md`: `opt_in: true`.

### Option B — opt OUT (no config change)

Leave `config/config.yaml` untouched. Drive the backfill with a transient override
so daily ingestion is not widened. Use a tiny inline driver that calls the existing
function once per symbol-list without persisting config:

```bash
cd /Users/jc_clawbot/git/quant_brain
.venv/bin/python - <<'PY'
from unittest.mock import patch
from ingestion import market_data
UNIVERSE = ["^GSPC","MSFT","AAPL","NVDA","AMZN","GOOGL","GOOG","META","BRK-B",
            "LLY","TSLA","AVGO","JPM","V","UNH","WMT","XOM","MA","JNJ","PG","HD","ORCL"]
with patch.object(market_data, "load_watchlist", lambda: UNIVERSE):
    files = market_data.fetch_historical("2025-01-01", "2026-06-19")
print(f"{len(files)} price file(s) touched")
PY
```

Record in `runs/progress.md`: `opt_in: false`.

## Step 4 — run the backfill (market data ONLY)

> Do **not** use `scripts/backfill.py` unmodified: it also runs SEC filings,
> earnings history, and (without `--skip-wiki`) wiki ingest — all out of scope.
> Call the market-data function directly.

**Option A (config updated) command:**

```bash
cd /Users/jc_clawbot/git/quant_brain
.venv/bin/python - <<'PY'
from ingestion import market_data
files = market_data.fetch_historical("2025-01-01", "2026-06-19")
print(f"{len(files)} price file(s) touched")
PY
```

**Option B:** use the inline driver shown in Step 3 (it does both steps at once).

Notes that make this correct:
- `end="2026-06-19"` is **mandatory** (yfinance end is exclusive → last bar
  2026-06-18; also matches existing filenames so dedup works).
- One shot, no per-day cap — `yf.download` paces itself.
- Already idempotent: existing files log `already exists — skipping` and are not
  re-fetched. Safe to re-run after any interruption.

## Step 5 — self-checks (non-authoritative)

- 22 files present: `ls raw/backfill/*_prices_2025-01-01_2026-06-19.json | wc -l` → 22.
- No stray scope writes: `git status --porcelain` shows only
  `raw/backfill/*` (and `config/config.yaml` iff opted in, and `plans/...`). No
  `wiki/`, `raw/news|filings|calendar|earnings/` changes.
- Spot-check one new file parses and has `trading_days == len(days)`.

These catch gross failures only. **The validator decides PASS/FAIL.**

## Step 6 — log + handoff

Append one block per iteration to `runs/progress.md`:

```
## iteration <N> — <YYYY-MM-DD HH:MM>
opt_in: <true|false>
command: <which option/command was run>
symbols_attempted: <count>
files_present_after: <count>/22
missing_after: [<symbols, if any>]
notes: <yfinance warnings, empties, retries>
handoff: validator
```

Also append a one-liner to the project `wiki/log.md`? **No** — out of scope for this
run (would violate acceptance.md criterion H). Keep all run bookkeeping inside
`plans/backfill-2025-2026/runs/`.

Then signal the validator to grade. The validator writes
`runs/validator-report-<N>.md` ending in `VERDICT: PASS|FAIL`.

## Optional: drop in the validator script

To make validation reproducible, create `plans/backfill-2025-2026/validate.py`
implementing acceptance.md checks A–J (glob the 22 files, `json.load`, assert
bounds, print a per-file table + final `VERDICT:` line). The validator may run it
or inline equivalent checks. This script is run **read-only** — it must never write
into `raw/`.
