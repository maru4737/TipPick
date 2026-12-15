#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.content.image_backfill import backfill_blog_images


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill two checked images into TipPick blog articles")
    parser.add_argument("--db", default="work/runtime/blog.sqlite3")
    parser.add_argument("--article-id")
    args = parser.parse_args()
    print(json.dumps(backfill_blog_images(args.db, args.article_id), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
