#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
exec python3 -m src.control.cli --db "${CONTROL_DB:-work/runtime/control.sqlite3}" --host "${CONTROL_HOST:-127.0.0.1}" --port "${CONTROL_PORT:-8731}" serve
