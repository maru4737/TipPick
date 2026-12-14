#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MARKER="# ai-blog-factory: daily-content"
ENTRY="0 6 * * * ${PROJECT_DIR}/ops/daily-content-request.sh >> ${PROJECT_DIR}/work/runtime/daily-content-cron.log 2>&1 ${MARKER}"
CURRENT="$(crontab -l 2>/dev/null || true)"

if grep -Fq "$MARKER" <<< "$CURRENT"; then
  echo "AI Blog Factory daily content cron is already installed."
  exit 0
fi

{
  [[ -z "$CURRENT" ]] || printf '%s\n' "$CURRENT"
  printf '%s\n' "$ENTRY"
} | crontab -
echo "Installed daily lifestyle content request at 06:00 local time."
