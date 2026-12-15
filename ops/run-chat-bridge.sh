#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
exec python3 -m src.chat_bridge.cli serve \
  --host "${CHAT_BRIDGE_HOST:-127.0.0.1}" \
  --port "${CHAT_BRIDGE_PORT:-9873}" \
  --profile-dir "${CHAT_BRIDGE_PROFILE_DIR:-work/runtime/chat-profile}"
