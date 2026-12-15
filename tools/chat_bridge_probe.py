#!/usr/bin/env python3
"""Report optional web-chat bridge capability without exposing profile secrets."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.chat_bridge.page_adapter import ChatPageAdapter


def probe_chat(profile_dir: Path) -> dict:
    bridge_url = os.environ.get("ABF_CHAT_BRIDGE_URL", "").strip()
    if not bridge_url:
        return {
            "provider": "chat_web",
            "status": "UNAVAILABLE",
            "profile_key": "web-text-instant",
            "reason": "BRIDGE_URL_NOT_CONFIGURED",
            "checks": {
                "text": "UNVERIFIED", "attachments": "UNVERIFIED",
                "image_generation": "UNVERIFIED", "vision": "UNVERIFIED",
                "restart_recovery": "UNVERIFIED",
            },
            "profile_present": profile_dir.exists(),
            "evidence_ref": None,
        }
    # The bridge endpoint is deliberately not called here. A configured URL is
    # not evidence that a browser session, model identity, or attachment flow works.
    return {
        "provider": "chat_web",
        "status": "UNAVAILABLE",
        "profile_key": "web-text-instant",
        "reason": "LIVE_PROBE_NOT_EXECUTED",
        "checks": {
            "text": "UNVERIFIED", "attachments": "UNVERIFIED",
            "image_generation": "UNVERIFIED", "vision": "UNVERIFIED",
            "restart_recovery": "UNVERIFIED",
        },
        "profile_present": profile_dir.exists(),
        "evidence_ref": None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile-dir", type=Path, default=Path("work/runtime/chat-profile"))
    args = parser.parse_args()
    print(json.dumps(probe_chat(args.profile_dir), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
