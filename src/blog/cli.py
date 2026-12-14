from __future__ import annotations

import argparse
from pathlib import Path

from .server import serve

def main() -> int:
    parser = argparse.ArgumentParser(prog="blog")
    parser.add_argument("--db", default="work/runtime/blog.sqlite3")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8732)
    parser.add_argument("--base-path", default="", help="reverse-proxy prefix, e.g. /blog")
    args = parser.parse_args()
    server = serve(args.db, args.host, args.port, args.base_path)
    print(f"Blog.Web listening on http://{args.host}:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.store.close()
        server.server_close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
