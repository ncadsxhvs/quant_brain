#!/bin/bash
# Daily ingest entry point for cron.
# Activates the project venv, loads .env, and runs daily_ingest.py.
# Logs are written to logs/ingest-YYYY-MM-DD.log.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$REPO/logs"
LOG_FILE="$LOG_DIR/ingest-$(date +%Y-%m-%d).log"

mkdir -p "$LOG_DIR"

# Load .env so ANTHROPIC_API_KEY is available
if [ -f "$REPO/.env" ]; then
  set -a
  # shellcheck source=/dev/null
  source "$REPO/.env"
  set +a
fi

echo "=== $(date '+%Y-%m-%d %H:%M:%S') starting ===" >> "$LOG_FILE"

"$REPO/.venv/bin/python" "$REPO/scripts/daily_ingest.py" >> "$LOG_FILE" 2>&1

echo "=== $(date '+%Y-%m-%d %H:%M:%S') done ===" >> "$LOG_FILE"

# Keep only last 30 log files (BSD-compatible: list newest-first, drop top 30)
ls -1t "$LOG_DIR"/ingest-*.log 2>/dev/null | tail -n +31 | xargs rm -f 2>/dev/null || true
