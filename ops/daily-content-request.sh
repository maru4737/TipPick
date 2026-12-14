#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
exec /usr/bin/python3 -m src.control.daily_content \
  --base-url "${ABF_CONTROL_URL:-http://127.0.0.1:8731}"
