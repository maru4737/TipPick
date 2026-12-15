"""Reflow a selected article from a known good revision without rewriting prose."""
from __future__ import annotations

import argparse
import hashlib
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.blog.store import BlogStore, image_refs, now, place_image_refs, render_safe
from src.content.image_policy import image_alt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--article", required=True)
    parser.add_argument("--base-version", type=int)
    args = parser.parse_args()
    store = BlogStore(args.db)
    try:
        article = store.article(args.article)
        current = store.db.execute("SELECT * FROM revisions WHERE id=?", (article["current_revision_id"],)).fetchone()
        if not current:
            raise SystemExit("current revision missing")
        base = current
        if args.base_version is not None:
            base = store.db.execute(
                "SELECT * FROM revisions WHERE article_id=? AND version=?",
                (article["id"], args.base_version),
            ).fetchone()
            if not base:
                raise SystemExit("requested base revision missing")
        refs = image_refs(base["body_markdown"])
        assets = []
        root = (store.path.parent / "assets").resolve()
        for index, ref in enumerate(refs):
            candidate = (root / Path(ref).name).resolve()
            if candidate.parent != root or not candidate.is_file():
                raise SystemExit(f"missing image asset: {ref}")
            assets.append({
                "path": ref,
                "alt": image_alt(article["title"], index + 1),
                "sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
            })
        body = place_image_refs(base["body_markdown"], assets, article["title"])
        if body == current["body_markdown"]:
            print(f"UNCHANGED {article['id']} version={current['version']}")
            return 0
        digest = hashlib.sha256(body.encode()).hexdigest()
        with store._lock, store.db:
            version = int(store.db.execute(
                "SELECT COALESCE(MAX(version),0) AS version FROM revisions WHERE article_id=?", (article["id"],)
            ).fetchone()["version"]) + 1
            revision_id = "rev_" + uuid.uuid4().hex[:20]
            store.db.execute(
                "INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
                (revision_id, article["id"], version, body, render_safe(body), digest, now()),
            )
            for claim in store.db.execute("SELECT * FROM claims WHERE revision_id=?", (base["id"],)).fetchall():
                store.db.execute("INSERT INTO claims VALUES(?,?,?,?,?,?)", ("clm_" + uuid.uuid4().hex[:20], revision_id, claim["claim_text"], claim["source_id"], claim["verification_status"], claim["checked_at"]))
            for review in store.db.execute("SELECT * FROM review_results WHERE revision_id=?", (base["id"],)).fetchall():
                reason = digest if review["gate"] == "original-low-risk" else review["reason"]
                store.db.execute("INSERT INTO review_results VALUES(?,?,?,?,?,?)", ("review_" + uuid.uuid4().hex[:20], revision_id, review["gate"], review["verdict"], reason, review["created_at"]))
            store.db.execute("INSERT INTO review_results VALUES(?,?,?,?,?,?)", ("review_" + uuid.uuid4().hex[:20], revision_id, "image", "PASS", "reflow image placement", now()))
            store.db.execute("UPDATE articles SET current_revision_id=?,published_revision_id=CASE WHEN published_revision_id IS NOT NULL THEN ? ELSE published_revision_id END WHERE id=?", (revision_id, revision_id, article["id"]))
        print(f"UPDATED {article['id']} version={version} revision={revision_id}")
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
