#!/bin/bash
# Install the three quant_brain cron entries (idempotent).
#
# Replaces any prior block delimited by "# quant_brain — start"/"end".
# Re-runs are safe.
#
# macOS note: on Sonoma+, /usr/sbin/cron needs Full Disk Access to write under
# ~/git/.... If your logs/ or raw/ never populate after install, check:
#   System Settings → Privacy & Security → Full Disk Access → add cron.

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
START="# quant_brain — start"
END="# quant_brain — end"

# Read current crontab (empty if none)
CURRENT="$(crontab -l 2>/dev/null || true)"

# Strip any prior quant_brain block
STRIPPED="$(printf '%s\n' "$CURRENT" | awk -v s="$START" -v e="$END" '
    BEGIN { inblock = 0 }
    $0 == s { inblock = 1; next }
    $0 == e { inblock = 0; next }
    !inblock { print }
')"

# Build the new block
BLOCK=$(cat <<EOF
$START
# Managed by scripts/install_crontab.sh — re-run to update.
TZ=America/New_York
PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
# Daily market data + filings + RSS news ingest
0  7 * * 1-5 $REPO/scripts/run_ingest.sh
# Event notifier (FOMC, witching, NYSE holidays, watchlist earnings)
15 7 * * 1-5 $REPO/scripts/run_notify.sh
# Robinhood news via headless Claude + MCP
30 7 * * 1-5 $REPO/scripts/fetch_robinhood_news.sh
$END
EOF
)

# Compose & install
{
  printf '%s\n' "$STRIPPED"
  printf '%s\n' "$BLOCK"
} | sed '/^$/N;/^\n$/D' | crontab -

echo "Installed. Current crontab:"
echo "----------"
crontab -l
echo "----------"
echo
echo "macOS reminder: if writes silently fail, grant /usr/sbin/cron Full Disk Access."
