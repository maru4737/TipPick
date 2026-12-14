from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

from .server import serve

DEFAULT_DB = Path("work/runtime/control.sqlite3")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8731


def http_json(base: str, path: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(base.rstrip("/") + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Control.Web unavailable: {exc.reason}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="control", description="AI Blog Factory emergency/local control CLI")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("status")
    sub.add_parser("commands")
    submit = sub.add_parser("submit")
    submit.add_argument("--file")
    submit.add_argument("--text")
    submit.add_argument("--target-team", default="pm")
    submit.add_argument("--client-request-id")
    pause = sub.add_parser("pause")
    pause.add_argument("--scope", required=True)
    resume = sub.add_parser("resume")
    resume.add_argument("--scope", required=True)
    args = parser.parse_args(argv)
    db = Path(args.db)
    if args.command == "serve":
        server = serve(db, args.host, args.port)
        print(f"Control.Web listening on http://{args.host}:{server.server_address[1]}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.service.close()
            server.server_close()
        return 0

    base = f"http://{args.host}:{args.port}"
    if args.command == "status":
        print(json.dumps(http_json(base, "/control/health"), ensure_ascii=False, indent=2))
    elif args.command == "commands":
        print(json.dumps(http_json(base, "/control/commands"), ensure_ascii=False, indent=2))
    elif args.command == "submit":
        if args.file:
            payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
        else:
            if not args.text:
                raise SystemExit("--text or --file is required")
            import uuid
            payload = {"clientRequestId": args.client_request_id or "cli-" + uuid.uuid4().hex, "targetTeam": args.target_team, "text": args.text}
        print(json.dumps(http_json(base, "/control/commands", "POST", payload), ensure_ascii=False, indent=2))
    elif args.command in {"pause", "resume"}:
        print(json.dumps(http_json(base, "/control/" + args.command, "POST", {"scope": args.scope}), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
