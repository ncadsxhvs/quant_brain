# quant_brain — Investment Wiki Schema

This file governs how Claude maintains the investment knowledge wiki. Read it before any ingest, query, or lint operation.

## Purpose

quant_brain is a personal investment analytics platform for US equities. The wiki is a persistent, compounding knowledge base that Claude writes and maintains. Raw data (news, filings, market data) flows in daily via automated ingestion. Claude processes that raw data into the wiki. The user queries the wiki via the investment agent or directly through Claude Code.

## Directory Map

```
wiki/
├── index.md          — Catalog of every wiki page (one line per page)
├── log.md            — Append-only chronological record of all operations
├── entities/         — One page per ticker (AAPL.md, MSFT.md, etc.)
├── sectors/          — Sector overviews (technology.md, financials.md, etc.)
├── macro/            — Macro environment pages (fed_policy.md, rates.md, etc.)
└── concepts/         — Investment concepts (dcf.md, pe_ratio.md, etc.)

raw/
├── ohlcv/TICKER.json — Daily OHLCV bars, one file per ticker (append-only; merged on every fetch)
├── earnings_history/TICKER.json — Past EPS actuals vs estimates per ticker
├── earnings/YYYY-MM-DD/ — Per-ticker fundamentals snapshots from yfinance (immutable)
├── calendar/         — Forward-looking earnings calendar JSON files (immutable)
├── news/YYYY-MM-DD/  — News articles as markdown (immutable, do not modify)
├── filings/TICKER/   — SEC filings as markdown (immutable)
├── options/          — Option chain snapshots (one-off / on-demand)
└── portfolios/       — Portfolio snapshots (one-off / on-demand)
```

### raw/ohlcv schema

```json
{
  "ticker": "NVDA",
  "source": "yfinance",
  "interval": "day",
  "bars": [
    {"date": "2024-01-02", "open": 49.16, "high": 49.21, "low": 47.51, "close": 48.08, "volume": 411254000}
  ]
}
```

Every backfill or daily fetch merges into the existing file: it reads what's
there, computes `last_known_date`, fetches only `[last_known + 1, end]`, and
writes the union (deduplicated by date). Re-running with the same range is a no-op.

## Wiki-Link Convention

Use `[[PAGENAME]]` to cross-reference pages. Examples: `[[AAPL]]`, `[[technology]]`, `[[fed_policy]]`. The pagename is the filename without extension. Always link tickers to their entity page and sectors to their sector page.

## Page Templates

### Entity Page (`wiki/entities/TICKER.md`)

```markdown
---
ticker: TICKER
name: Full Company Name
sector: sector-name
updated: YYYY-MM-DD
sources: N
---

# TICKER — Full Company Name

## Investment Thesis
[2-4 sentence synthesis of the core long-term thesis. Update whenever the picture changes.]

## Business Overview
[What the company does, key revenue segments, competitive moat.]

## Financials (as of YYYY-MM-DD)
- **Price**: $XXX | **Market Cap**: $XXXb
- **P/E (TTM)**: XX | **Forward P/E**: XX | **P/S**: XX
- **Revenue Growth (YoY)**: XX% | **EPS Growth (YoY)**: XX%
- **Analyst Target**: $XXX (mean) | Range: $XXX–$XXX

## Recent Events
[Bullet list of significant recent news, earnings beats/misses, product launches, macro impacts — reverse chronological. Keep last 90 days.]

## Risks
[3-5 key risks: competitive, regulatory, macro, execution.]

## Earnings
- Next earnings: YYYY-MM-DD (estimated)
- Last report: YYYY-MM-DD — [beat/miss/inline] on EPS, [beat/miss/inline] on revenue

## Related Pages
- Sector: [[sector-name]]
- Competitors: [[TICKER2]], [[TICKER3]]
- Concepts: [[relevant-concept]]
```

### Sector Page (`wiki/sectors/SECTOR.md`)

```markdown
---
sector: sector-name
updated: YYYY-MM-DD
---

# Sector: Sector Name

## Overview
[Current state of the sector — growth drivers, headwinds, macro sensitivity.]

## Holdings in Watchlist
[List of tracked tickers in this sector with one-line status each.]

## Key Themes
[3-5 themes driving this sector right now.]

## Macro Linkages
[How this sector responds to rates, dollar, inflation, etc.]

## Related Pages
- Macro: [[fed_policy]], [[rates]]
```

### Macro Page (`wiki/macro/TOPIC.md`)

```markdown
---
topic: topic-slug
updated: YYYY-MM-DD
---

# Topic Name

## Current State
[Where things stand right now — data, recent developments.]

## Market Impact
[How this affects equities, sectors, watchlist names.]

## Key Dates / Events
[Upcoming scheduled releases, meetings, expirations.]

## Historical Context
[Brief relevant history — what happened last time conditions were similar.]

## Related Pages
- [[sector-name]], [[TICKER]]
```

### Concept Page (`wiki/concepts/CONCEPT.md`)

```markdown
---
concept: concept-slug
updated: YYYY-MM-DD
---

# Concept Name

## Definition
[Clear, concise definition.]

## How It's Used Here
[How this concept applies in our investment analysis.]

## Related Pages
- [[relevant-ticker]], [[related-concept]]
```

---

## Daily Operations (crontabs)

Production scheduling is done by **OS-level cron** (not the in-process APScheduler at
`ingestion/scheduler.py`, which is kept for dev convenience only).

Three weekday jobs, all in `America/New_York`:

| Time | Script | Purpose |
|---|---|---|
| 07:00 | `scripts/run_ingest.sh` | yfinance market data, EDGAR filings, RSS news, earnings calendar |
| 07:15 | `scripts/run_notify.sh` | Event notifier → `wiki/alerts/YYYY-MM-DD.md` + optional email |
| 07:30 | `scripts/fetch_robinhood_news.sh` | Robinhood news via headless `claude --print` + `robinhood-trading` MCP |

Install or refresh the crontab with: `scripts/install_crontab.sh` (idempotent —
re-running replaces the prior `# quant_brain — start/end` block).

**macOS Full Disk Access caveat**: on Sonoma+, `/usr/sbin/cron` needs FDA to write
under `~/git/...`. Grant via System Settings → Privacy & Security → Full Disk Access.
Without it, jobs run but file writes silently fail.

### Adding a new ticker

`python scripts/add_ticker.py TICKER [--alias "Name"] [--backfill-start YYYY-MM-DD]`

Idempotent: updates `config/config.yaml` (watchlist + news_aliases), fetches
historical prices, filings, earnings history, today's snapshot, files the wiki
entity page via `agent/wiki_ingest.py`, and appends a `wiki/log.md` entry. Re-running
on an already-tracked ticker is safe.

### Alerts directory (`wiki/alerts/`)

One markdown file per day. Schema:

```markdown
---
date: YYYY-MM-DD
events: N
---

# Alerts — YYYY-MM-DD

## Next 7 days
### Earnings (watchlist)
### Triple witching
### NYSE holiday / early close

## Next 14 days — FOMC
```

Sources:
- **FOMC** — hand-curated `config/fomc_dates.yaml`. **Annual maintenance**: in early Q1
  each year the Fed publishes the next year's tentative schedule; add it. `notify_dates.py`
  warns when the last entry is within 30 days of today.
- **Triple/quad witching** — computed (3rd Friday of Mar/Jun/Sep/Dec).
- **NYSE holidays + early closes** — `pandas_market_calendars` (NYSE schedule).
- **Watchlist earnings** — read from the latest `raw/calendar/*_earnings.json` (produced
  by the 07:00 ingest), filtered to next 7 days.

Email digest (optional): set `SMTP_HOST/PORT/USER/PASS/TO` in `.env`. Sent only when
≥1 event is in the next 7 days. For Gmail, generate an App Password (2FA required).

---

## Operations

### Ingest

When processing new raw files into the wiki:

1. Read `wiki/index.md` to understand the current wiki state.
2. For each raw file:
   - Identify which tickers, sectors, or macro topics it touches.
   - Read the existing entity/sector/macro page(s) if they exist.
   - Update or create the relevant page(s) using the templates above.
   - Add newly created pages to `wiki/index.md`.
3. Append one log entry per source to `wiki/log.md` (format below).
4. After processing all files, update `wiki/index.md` if new pages were created.

**Rules:**
- Never modify files in `raw/` — they are immutable source records.
- Keep entity pages current — if new data contradicts old, update it and note the change.
- Recent Events section: keep only last 90 days, summarize older events into the thesis section if important.
- When a filing arrives (8-K, 10-K, 10-Q): update the entity page financials and add to Recent Events.

### Query

When the user asks a question:

1. Read `wiki/index.md` to find relevant pages.
2. Read those pages fully.
3. Answer with citations to specific wiki pages: `[source: wiki/entities/AAPL.md]`.
4. Surface risks alongside upside — never one-sided.
5. If the answer required synthesis that isn't already in the wiki, offer to file it back as a new wiki page.

### Lint

When asked to health-check the wiki:

1. Check for orphan pages (no inbound links from index or other pages).
2. Flag pages not updated in >30 days for watchlist entities.
3. Identify concepts mentioned in entity pages but lacking their own concept page.
4. Note contradictions between pages.
5. Suggest 3-5 new sources or topics worth investigating.

---

## Log Format

```
## [YYYY-MM-DD HH:MM] TYPE | TICKER or TOPIC | Brief description
```

Examples:
```
## [2026-06-18 07:15] ingest | AAPL | 8-K filing: Q2 earnings beat, $1.53 EPS vs $1.48 est
## [2026-06-18 07:30] ingest | macro | Fed minutes: hawkish tone, rate cut pushed to Q4
## [2026-06-18 09:00] query | NVDA | Investment thesis query — answer filed to wiki/entities/NVDA.md
## [2026-06-18 18:00] lint | all | Weekly health check — 2 orphan pages found, 1 stale page flagged
```

---

## Index Format (`wiki/index.md`)

```markdown
# Wiki Index

Last updated: YYYY-MM-DD

## Entities
| Page | Ticker | Sector | Updated | Summary |
|------|--------|--------|---------|---------|
| [[AAPL]] | AAPL | Technology | YYYY-MM-DD | One-line thesis summary |

## Sectors
| Page | Updated | Summary |
|------|---------|---------|
| [[technology]] | YYYY-MM-DD | One-line overview |

## Macro
| Page | Updated | Summary |
|------|---------|---------|
| [[fed_policy]] | YYYY-MM-DD | One-line current state |

## Concepts
| Page | Updated | Summary |
|------|---------|---------|
| [[dcf]] | YYYY-MM-DD | One-line definition |
```

---

## Style Rules

- Write for a sophisticated individual investor with mixed fundamental, macro, and momentum orientation.
- Be specific: name the numbers, name the risks, name the catalysts.
- Cite dates on all data points.
- Prefer updating existing pages over creating new ones — only create a new page when an entity, sector, or concept genuinely warrants its own page.
- Keep pages concise — a good entity page is 300-600 words. Cut ruthlessly.
