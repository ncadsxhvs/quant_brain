#!/bin/bash
# Daily Robinhood news fetch via headless Claude + robinhood-trading MCP.
# Driven by the prompt at scripts/prompts/rh_news.md.
#
# Cron requirements:
#   - `claude` on PATH (install_crontab.sh prepends /opt/homebrew/bin).
#   - Robinhood MCP configured at the user level (~/.claude.json).

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$REPO/logs"
LOG_FILE="$LOG_DIR/rh-news-$(date +%Y-%m-%d).log"
PROMPT_FILE="$REPO/scripts/prompts/rh_news.md"

mkdir -p "$LOG_DIR"

if [ -f "$REPO/.env" ]; then
  set -a
  # shellcheck source=/dev/null
  source "$REPO/.env"
  set +a
fi

echo "=== $(date '+%Y-%m-%d %H:%M:%S') starting rh-news ===" >> "$LOG_FILE"

# Headless invocation. Notes:
#   --print:                  non-interactive, exits after response
#   --output-format text:     human-readable log
#   --permission-mode auto:   auto-allow allow-listed tools without prompting
#   --allowed-tools:          lock to robinhood MCP + Read/Write + Bash(date *)
#   --add-dir:                grant filesystem access to the repo
PROMPT="$(cat "$PROMPT_FILE")"

ALLOWED_TOOLS="mcp__robinhood-trading__search,mcp__robinhood-trading__get_equity_quotes,mcp__robinhood-trading__get_equity_fundamentals,mcp__robinhood-trading__get_earnings_results,mcp__robinhood-trading__get_equity_historicals,Read,Write,Bash(date:*),Bash(mkdir:*)"

claude \
  --print \
  --output-format text \
  --permission-mode acceptEdits \
  --add-dir "$REPO" \
  --allowed-tools "$ALLOWED_TOOLS" \
  "$PROMPT" \
  >> "$LOG_FILE" 2>&1

echo "=== $(date '+%Y-%m-%d %H:%M:%S') done rh-news ===" >> "$LOG_FILE"

ls -1t "$LOG_DIR"/rh-news-*.log 2>/dev/null | tail -n +31 | xargs rm -f 2>/dev/null || true
