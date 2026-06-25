#!/bin/bash
# Daily event-notifier entry point for cron.
# Mirrors run_ingest.sh: activates the venv, loads .env, logs to logs/.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
LOG_DIR="$REPO/logs"
LOG_FILE="$LOG_DIR/notify-$(date +%Y-%m-%d).log"

mkdir -p "$LOG_DIR"

if [ -f "$REPO/.env" ]; then
  set -a
  # shellcheck source=/dev/null
  source "$REPO/.env"
  set +a
fi

echo "=== $(date '+%Y-%m-%d %H:%M:%S') starting notify ===" >> "$LOG_FILE"

"$REPO/.venv/bin/python" "$REPO/scripts/notify_dates.py" >> "$LOG_FILE" 2>&1

echo "=== $(date '+%Y-%m-%d %H:%M:%S') done notify ===" >> "$LOG_FILE"

# Keep only last 30 log files (BSD-compatible: list newest-first, drop top 30)
ls -1t "$LOG_DIR"/notify-*.log 2>/dev/null | tail -n +31 | xargs rm -f 2>/dev/null || true
