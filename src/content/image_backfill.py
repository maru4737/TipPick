from __future__ import annotations

import hashlib
from pathlib import Path

from src.blog.store import BlogStore, image_refs
from src.content.pipeline import ImageStudio
from src.content.image_policy import image_alt, image_generation_prompt


REQUIRED_IMAGE_COUNT = 2


def backfill_blog_images(db_path: str | Path, article_id: str | None = None) -> list[dict]:
    """Backfill every article with two self-owned, technically checked images."""
    db_path = Path(db_path)
    store = BlogStore(db_path)
    studio = ImageStudio(db_path.parent / "assets")
    report: list[dict] = []
    try:
        query = "SELECT id,title,current_revision_id,published_revision_id FROM articles"
        params: tuple[str, ...] = ()
        if article_id:
            query += " WHERE id=? OR slug=?"
            params = (article_id, article_id)
        query += " ORDER BY created_at"
        rows = store.db.execute(query, params).fetchall()
        for row in rows:
            revision_id = row["published_revision_id"] or row["current_revision_id"]
            revision = store.db.execute("SELECT body_markdown FROM revisions WHERE id=?", (revision_id,)).fetchone()
            if not revision:
                report.append({"articleId": row["id"], "title": row["title"], "status": "SKIPPED", "reason": "revision missing"})
                continue
            assets: list[dict] = []
            asset_root = (db_path.parent / "assets").resolve()
            for ref in image_refs(revision["body_markdown"]):
                candidate = (asset_root / Path(ref).name).resolve()
                if candidate.parent != asset_root or not candidate.is_file():
                    continue
                data = candidate.read_bytes()
                if candidate.suffix.lower() == ".svg" and not studio.is_situation_illustration_bytes(data):
                    continue
                assets.append({
                    "path": ref,
                    "alt": image_alt(row["title"], len(assets) + 1),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "kind": "existing-asset",
                    "placement": "after_intro" if len(assets) == 0 else "before_steps",
                })
                if len(assets) >= REQUIRED_IMAGE_COUNT:
                    break
            while len(assets) < REQUIRED_IMAGE_COUNT:
                index = len(assets) + 1
                version = studio.make_situation_illustration(
                    f"backfill-{row['id']}-{index}", revision_id,
                    image_generation_prompt(row["title"], 1), "design-team-backfill", scene_index=index,
                )
                if not studio.technical_check(version):
                    raise RuntimeError(f"generated asset failed technical check: {row['id']}")
                filename = f"backfill-{row['id']}-{index}-{version.sha256}.svg"
                assets.append({
                    "path": f"/blog/assets/{filename}",
                    "alt": image_alt(row["title"], index),
                    "sha256": version.sha256,
                    "kind": "self-owned-diagram",
                    "placement": "after_intro" if index == 1 else "before_steps",
                })
            before_refs = image_refs(revision["body_markdown"])
            before = len(before_refs)
            updated = store.backfill_required_images(row["id"], assets)
            after_revision = store.db.execute("SELECT body_markdown FROM revisions WHERE id=?", (updated["current_revision_id"],)).fetchone()
            after_refs = image_refs(after_revision["body_markdown"]) if after_revision else []
            after = len(after_refs)
            report.append({"articleId": row["id"], "title": row["title"], "status": "UPDATED" if after_refs != before_refs else "UNCHANGED", "before": before, "after": after})
        referenced = set()
        current_revision_ids = set()
        for article in store.db.execute("SELECT current_revision_id,published_revision_id FROM articles").fetchall():
            current_revision_ids.add(article["current_revision_id"])
            if article["published_revision_id"]:
                current_revision_ids.add(article["published_revision_id"])
        for revision in store.db.execute("SELECT id,body_markdown FROM revisions").fetchall():
            if revision["id"] not in current_revision_ids:
                continue
            referenced.update(image_refs(revision["body_markdown"]))
        for candidate in (db_path.parent / "assets").glob("*.svg"):
            if not candidate.name.startswith(("backfill-", "cover-")):
                continue
            if studio.is_situation_illustration_bytes(candidate.read_bytes()):
                continue
            if f"/blog/assets/{candidate.name}" not in referenced:
                candidate.unlink()
        return report
    finally:
        store.close()
