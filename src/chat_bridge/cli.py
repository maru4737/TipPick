from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tools.chat_bridge_probe import probe_chat


class BridgeHandler(BaseHTTPRequestHandler):
    profile_dir = Path("work/runtime/chat-profile")

    def log_message(self, fmt, *args):
        return

    def _json(self, status: int, value: dict) -> None:
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health/live":
            self._json(200, {"status": "alive", "service": "chat-bridge"})
        elif self.path == "/ready":
            self._json(200, probe_chat(self.profile_dir))
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        # No hidden endpoint or session-cookie automation is enabled. Until a
        # verified browser adapter is injected, fail closed and preserve work upstream.
        if self.path == "/execute":
            self._json(503, {"error": "BRIDGE_UNAVAILABLE", "state": "WAITING_PROVIDER"})
        else:
            self._json(404, {"error": "not found"})


def serve(host: str = "127.0.0.1", port: int = 9873, profile_dir: Path = Path("work/runtime/chat-profile")):
    BridgeHandler.profile_dir = profile_dir
    server = ThreadingHTTPServer((host, port), BridgeHandler)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("serve")
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=9873)
    command.add_argument("--profile-dir", type=Path, default=Path("work/runtime/chat-profile"))
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.host, args.port, args.profile_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
