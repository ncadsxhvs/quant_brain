You are running headlessly via cron. Do not ask questions. Do not pause for confirmation.

# Goal

Fetch Robinhood news for every ticker in the quant_brain watchlist, save each
article as a markdown file under `raw/news/<today's ISO date>/`, and log a
summary line per ticker.

# Steps

1. Read `/Users/ddctu/git/quant_brain/config/config.yaml`. Parse the `watchlist`
   list. Skip any ticker starting with `^` (indices).

2. Determine today's ISO date by running `date +%Y-%m-%d` via Bash. Call this `TODAY`.

3. Ensure the directory `/Users/ddctu/git/quant_brain/raw/news/$TODAY/` exists.

4. For each remaining ticker:
   - Call the `robinhood-trading` MCP `search` tool with the ticker symbol to
     confirm it resolves. If the search returns nothing for a ticker, skip it
     and note in your summary.
   - Try to fetch news. The robinhood-trading MCP exposes the following
     news-relevant tools: `get_equity_quotes`, `get_equity_fundamentals`,
     `get_earnings_results`, `get_equity_historicals`. There may not be a
     dedicated `news` tool. If none of the available tools returns article-style
     text, write a single stub file at
     `/Users/ddctu/git/quant_brain/raw/news/$TODAY/_rh_no_news_endpoint.md` with
     content "Robinhood MCP did not expose a news endpoint on this date — stub
     written so this is auditable. Date: $TODAY." and treat that as the run's
     entire output for news. Do not loop further. Then jump to step 6.

5. For each article returned for a ticker:
   - Compute slug = first 12 hex chars of MD5(article URL).
   - If `raw/news/$TODAY/<slug>.md` already exists, skip.
   - Otherwise write a markdown file at that path with this exact structure:

     ```
     # <article title>

     **Source**: Robinhood
     **Published**: <published date or timestamp>
     **URL**: <article url>

     ## Summary

     <article body or summary>
     ```

6. After processing all tickers, append one line per ticker to
   `/Users/ddctu/git/quant_brain/wiki/log.md`. Format (one per ticker):

   `## [<YYYY-MM-DD HH:MM>] ingest | <TICKER> | robinhood news: <N> new articles`

   Use the current local timestamp.

7. As your final output, print exactly one line:

   `rh-news: T tickers, A articles, S skipped`

   where T is total tickers processed, A is total new articles written across
   all tickers, S is total skipped (duplicates + tickers with no results).

# Constraints

- Do not edit any file outside `raw/news/` or `wiki/log.md`.
- Do not modify `config/config.yaml`.
- Do not call any MCP tool other than `robinhood-trading` family.
- If a single ticker errors, note it in your summary and continue with the next ticker.
