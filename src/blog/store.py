from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS categories(id TEXT PRIMARY KEY,slug TEXT UNIQUE NOT NULL,name TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY,slug TEXT UNIQUE NOT NULL,category_id TEXT NOT NULL,title TEXT NOT NULL,summary TEXT NOT NULL,status TEXT NOT NULL, current_revision_id TEXT,published_revision_id TEXT,published_at TEXT,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions(id TEXT PRIMARY KEY,article_id TEXT NOT NULL,version INTEGER NOT NULL,body_markdown TEXT NOT NULL,rendered_safe_html TEXT NOT NULL,content_hash TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(article_id,version));
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,canonical_url TEXT UNIQUE NOT NULL,publisher TEXT NOT NULL,use_allowed INTEGER NOT NULL,checked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS claims(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL,claim_text TEXT NOT NULL,source_id TEXT NOT NULL,verification_status TEXT NOT NULL,checked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_results(id TEXT PRIMARY KEY,revision_id TEXT NOT NULL,gate TEXT NOT NULL,verdict TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL);
"""

REQUIRED_IMAGE_COUNT = 2
IMAGE_REF_RE = re.compile(r"!\[[^\]]{1,200}\]\((/blog/assets/[A-Za-z0-9._-]+)\)")
IMAGE_LINE_RE = re.compile(r"^[ \t]*!\[[^\]]{1,200}\]\(/blog/assets/[A-Za-z0-9._-]+\)[ \t]*(?:\n|$)", re.MULTILINE)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def render_safe(markdown: str) -> str:
    blocks: list[tuple[str, str, str]] = []
    paragraph: list[str] = []
    code: list[str] = []
    language = ""
    in_code = False

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(("text", "", "\n".join(paragraph).strip()))
            paragraph.clear()

    for line in markdown.strip().splitlines():
        marker = line.strip()
        if in_code:
            if marker.startswith("```"):
                blocks.append(("code", language, "\n".join(code)))
                code.clear()
                language = ""
                in_code = False
            else:
                code.append(line)
        elif marker.startswith("```"):
            flush_paragraph()
            language = re.sub(r"[^a-zA-Z0-9_-]", "", marker[3:].strip())[:32]
            in_code = True
        elif marker:
            image_match = re.fullmatch(r"!\[([^\]]{1,200})\]\((/blog/assets/[A-Za-z0-9._-]+)\)", marker)
            if image_match:
                flush_paragraph()
                blocks.append(("image", image_match.group(2), image_match.group(1)))
            else:
                paragraph.append(line)
        else:
            flush_paragraph()
    if in_code:
        blocks.append(("code", language, "\n".join(code)))
    flush_paragraph()

    rendered = []
    for kind, language, body in blocks:
        if kind == "code":
            class_name = f' class="language-{language}"' if language else ""
            rendered.append(f'<pre style="margin:20px 0;padding:18px;overflow:auto;border:1px solid #d9e7e0;border-radius:14px;background:#f0f7f3;color:#183c34;font:14px/1.7 ui-monospace,SFMono-Regular,Menlo,monospace"><code{class_name}>{html.escape(body)}</code></pre>')
            continue
        if kind == "image":
            # Keep alt text for screen readers, but do not expose the internal
            # generation description as a repeated visible caption.
            rendered.append('<figure class="article-image"><img src="' + html.escape(language, quote=True) + '" alt="' + html.escape(body, quote=True) + '" loading="lazy"></figure>')
            continue
        safe = html.escape(body)
        safe = re.sub(r"^### (.+)$", r"<h3>\1</h3>", safe)
        safe = re.sub(r"^## (.+)$", r"<h2>\1</h2>", safe)
        safe = re.sub(r"^# (.+)$", r"<h1>\1</h1>", safe)
        safe = safe.replace("\n", "<br>")
        rendered.append(safe if safe.startswith("<h") else "<p>" + safe + "</p>")
    return "".join(rendered)


def image_refs(markdown: str) -> list[str]:
    """Return unique, safe blog asset references in document order."""
    return list(dict.fromkeys(IMAGE_REF_RE.findall(markdown or "")))


def place_image_refs(markdown: str, assets: list[dict[str, Any]], fallback_alt: str = "본문 이미지") -> str:
    """Place authoritative images between related prose sections.

    Image lines are removed first so a design retry cannot leave a duplicate
    cover at the top of the article. The first image follows the introduction;
    the second is placed before a method/steps section when one exists, or at
    roughly two-thirds of the prose.
    """
    clean = IMAGE_LINE_RE.sub("", markdown or "")
    blocks = [block.strip() for block in re.split(r"\n\s*\n", clean) if block.strip()]
    if not assets:
        return "\n\n".join(blocks)
    image_blocks = [
        f"![{str(asset.get('alt') or fallback_alt)[:200]}]({asset['path']})"
        for asset in assets
        if re.fullmatch(r"/blog/assets/[A-Za-z0-9._-]+", str(asset.get("path") or ""))
    ]
    if not image_blocks:
        return "\n\n".join(blocks)
    prose_count = len(blocks)
    first_at = min(prose_count, max(1, int(prose_count * 0.28)))
    second_anchor = next(
        (index for index, block in enumerate(blocks)
         if index > first_at and re.search(r"^#{1,3}\s*(?:방법|단계|정리|체크|시작|이렇게|해보)", block)),
        None,
    )
    second_at = second_anchor if second_anchor is not None else min(prose_count, max(first_at + 1, round(prose_count * 0.68)))
    insertions: dict[int, list[str]] = {first_at: [image_blocks[0]]}
    if len(image_blocks) > 1:
        insertions.setdefault(second_at, []).append(image_blocks[1])
    for image in image_blocks[2:]:
        insertions.setdefault(prose_count, []).append(image)
    output: list[str] = []
    for index in range(prose_count + 1):
        output.extend(insertions.get(index, []))
        if index < prose_count:
            output.append(blocks[index])
    return "\n\n".join(output)


class PublishGateError(Exception):
    pass


class BlogStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()
        self._seed_categories()

    def close(self) -> None:
        self.db.close()

    def _seed_categories(self) -> None:
        for slug, name in (("life", "생활"), ("pc", "PC"), ("mobile", "모바일")):
            self.db.execute("INSERT OR IGNORE INTO categories VALUES(?,?,?,1)", ("cat_" + slug, slug, name))
        self.db.commit()

    def categories(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            """SELECT c.slug,c.name,COUNT(a.id) AS published_count
               FROM categories c
               LEFT JOIN articles a ON a.category_id=c.id AND a.status='PUBLISHED'
               WHERE c.enabled=1
               GROUP BY c.id,c.slug,c.name
               ORDER BY CASE c.slug WHEN 'life' THEN 0 WHEN 'pc' THEN 1 WHEN 'mobile' THEN 2 ELSE 3 END, c.name"""
        ).fetchall()
        return [dict(row) for row in rows]

    def category(self, slug: str) -> dict[str, Any] | None:
        row = self.db.execute(
            """SELECT c.slug,c.name,COUNT(a.id) AS published_count
               FROM categories c
               LEFT JOIN articles a ON a.category_id=c.id AND a.status='PUBLISHED'
               WHERE c.enabled=1 AND c.slug=?
               GROUP BY c.id,c.slug,c.name""",
            (slug,),
        ).fetchone()
        return dict(row) if row else None

    def create_draft(self, slug: str, category: str, title: str, summary: str, body_markdown: str) -> dict[str, Any]:
        category_row = self.db.execute("SELECT id FROM categories WHERE slug=? AND enabled=1", (category,)).fetchone()
        if not category_row:
            raise PublishGateError("category is not enabled")
        article_id = "art_" + uuid.uuid4().hex[:20]
        revision_id = "rev_" + uuid.uuid4().hex[:20]
        content_hash = hashlib.sha256(body_markdown.encode()).hexdigest()
        self.db.execute("INSERT INTO articles VALUES(?,?,?,?,?,?,?,?,?,?)", (article_id, slug, category_row["id"], title, summary, "DRAFT", revision_id, None, None, now()))
        self.db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)", (revision_id, article_id, 1, body_markdown, render_safe(body_markdown), content_hash, now()))
        self.db.commit()
        return self.article(article_id)

    def add_source(self, article_id: str, url: str, publisher: str, use_allowed: bool = False) -> str:
        existing = self.db.execute('SELECT id FROM sources WHERE canonical_url=?', (url,)).fetchone()
        if existing:
            return existing['id']
        source_id = "src_" + uuid.uuid4().hex[:20]
        self.db.execute("INSERT INTO sources VALUES(?,?,?,?,?)", (source_id, url, publisher, int(use_allowed), now()))
        self.db.commit()
        return source_id

    def save_reviewed_draft(self, slug: str, draft: dict, source: dict | None, command_id: str, category: str = "pc", independent_review: dict | None = None, review_db=None) -> dict:
        """Commit a reviewed draft; attach a source only when one actually exists."""
        source = source or {}
        claims_data = draft.get('claims') or []
        from src.content.orchestrator import is_high_risk_draft
        draft_hash = hashlib.sha256(json.dumps(draft,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        confirmed_review = False
        if review_db is not None and (independent_review or {}).get('verdict') == 'PASS':
            for row in review_db.execute("SELECT result_json,receipt_json FROM content_steps WHERE command_id=? AND team='qa-security' AND state='SUCCEEDED'",(command_id,)):
                result = json.loads(row['result_json'] or '{}')
                receipt = json.loads(row['receipt_json'] or '{}')
                if (result == independent_review and result.get('draftHash') == draft_hash
                    and receipt.get('model') and receipt.get('receiptStatus') != 'UNRECONCILED'
                    and all(isinstance(receipt.get(k),int) and receipt[k]>=0 for k in ('input_tokens','output_tokens'))):
                    confirmed_review = True
        original_tip = not claims_data and not is_high_risk_draft(draft) and confirmed_review
        if original_tip:
            # Unused discovery results are not citations or licensed material.
            source = {}
        source_url = source.get('url')
        body=draft['body_markdown']
        image_assets = list(draft.get('image_assets') or [])
        if not image_assets and draft.get('image_asset'):
            image_assets = [draft['image_asset']]
        image_hashes: list[str] = []
        for image_asset in image_assets:
            image_path = image_asset.get('path')
            if not re.fullmatch(r'/blog/assets/[A-Za-z0-9._-]+', str(image_path or '')):
                raise PublishGateError('image asset path is invalid')
            candidate = (self.path.parent / 'assets' / Path(image_path).name).resolve()
            if candidate.parent != (self.path.parent / 'assets').resolve() or not candidate.is_file():
                raise PublishGateError('image asset file is missing')
            image_hashes.append(hashlib.sha256(candidate.read_bytes()).hexdigest())
        if len(image_hashes) >= REQUIRED_IMAGE_COUNT and len(set(image_hashes[:REQUIRED_IMAGE_COUNT])) < REQUIRED_IMAGE_COUNT:
            raise PublishGateError('image assets must be distinct')
        if image_assets:
            body = place_image_refs(body, image_assets, str(draft.get('title') or '본문 이미지'))
        if source_url:
            body += '\n\n출처: ' + str(source_url)
        digest=hashlib.sha256(body.encode()).hexdigest()
        with self._lock,self.db:
            existing=self.db.execute('SELECT * FROM articles WHERE slug=?',(slug,)).fetchone()
            if existing:
                revision=self.db.execute('SELECT * FROM revisions WHERE id=?',(existing['current_revision_id'],)).fetchone()
                claims=self.db.execute('SELECT * FROM claims WHERE revision_id=?',(existing['current_revision_id'],)).fetchall()
                reviews=self.db.execute("SELECT * FROM review_results WHERE revision_id=? AND gate='content' AND verdict='PASS' AND reason=?",(existing['current_revision_id'],command_id)).fetchall()
                expected_claims = len(claims_data) if source_url else 0
                if not revision or revision['content_hash']!=digest or len(claims)!=expected_claims or not reviews or any(c['verification_status']!='VERIFIED' for c in claims):
                    raise PublishGateError('existing draft is incomplete or differs from reviewed revision')
                return dict(existing)
            aid='art_'+uuid.uuid4().hex[:20]
            rid='rev_'+uuid.uuid4().hex[:20]
            category_row = self.db.execute('SELECT id FROM categories WHERE slug=? AND enabled=1', (category,)).fetchone()
            if not category_row:
                raise PublishGateError('category is not enabled')
            self.db.execute('INSERT INTO articles VALUES(?,?,?,?,?,?,?,?,?,?)',(aid,slug,category_row['id'],draft['title'],draft['summary'],'DRAFT',rid,None,None,now()))
            self.db.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?,?)',(rid,aid,1,body,render_safe(body),digest,now()))
            if source_url:
                sid='src_'+uuid.uuid4().hex[:20]
                self.db.execute(
                    'INSERT OR IGNORE INTO sources(id,canonical_url,publisher,use_allowed,checked_at) VALUES(?,?,?,?,?)',
                    (sid, source_url, source.get('publisher') or '참고 자료', int(source.get('use_allowed', True)), now()),
                )
                src=self.db.execute('SELECT * FROM sources WHERE canonical_url=?',(source_url,)).fetchone()
                for claim in claims_data:
                    self.db.execute('INSERT INTO claims VALUES(?,?,?,?,?,?)',('clm_'+uuid.uuid4().hex[:20],rid,claim['text'],src['id'],'VERIFIED',now()))
            self.db.execute('INSERT INTO review_results VALUES(?,?,?,?,?,?)',('review_'+uuid.uuid4().hex[:20],rid,'content','PASS',command_id,now()))
            if original_tip:
                self.db.execute('INSERT INTO review_results VALUES(?,?,?,?,?,?)',
                    ('review_'+uuid.uuid4().hex[:20],rid,'original-low-risk','PASS',digest,now()))
        return self.article(aid)

    def add_claim(self, article_id: str, claim_text: str, source_id: str, verified: bool = False) -> str:
        article = self.article(article_id)
        claim_id = "clm_" + uuid.uuid4().hex[:20]
        self.db.execute("INSERT INTO claims VALUES(?,?,?,?,?,?)", (claim_id, article["current_revision_id"], claim_text, source_id, "VERIFIED" if verified else "UNVERIFIED", now()))
        self.db.commit()
        return claim_id

    def add_review(self, article_id: str, gate: str, verdict: str, reason: str) -> None:
        article = self.article(article_id)
        self.db.execute("INSERT INTO review_results VALUES(?,?,?,?,?,?)", ("review_" + uuid.uuid4().hex[:20], article["current_revision_id"], gate, verdict, reason, now()))
        self.db.commit()

    def publish(self, article_id: str) -> dict[str, Any]:
        article = self.article(article_id)
        if article["status"] == "PUBLISHED":
            return article
        revision_id = article["current_revision_id"]
        sources = self.db.execute("SELECT s.* FROM sources s JOIN claims c ON c.source_id=s.id WHERE c.revision_id=?", (revision_id,)).fetchall()
        claims = self.db.execute("SELECT * FROM claims WHERE revision_id=?", (revision_id,)).fetchall()
        reviews = self.db.execute("SELECT * FROM review_results WHERE revision_id=?", (revision_id,)).fetchall()
        failures = []
        revision = self.db.execute('SELECT * FROM revisions WHERE id=?', (revision_id,)).fetchone()
        from src.content.orchestrator import is_high_risk_draft
        original_tip = (not claims and revision and not is_high_risk_draft({
            **article, 'body_markdown': revision['body_markdown']})
            and any(row['gate']=='original-low-risk' and row['verdict']=='PASS'
                    and row['reason']==hashlib.sha256(revision['body_markdown'].encode()).hexdigest()
                    for row in reviews))
        if not claims and not original_tip:
            failures.append("no claims")
        if any(row["verification_status"] != "VERIFIED" for row in claims):
            failures.append("unverified claim")
        if not original_tip and (not sources or any(not row["use_allowed"] for row in sources)):
            failures.append("source license/use permission not verified")
        if not any(row["gate"] == "content" and row["verdict"] == "PASS" for row in reviews):
            failures.append("content review gate not passed")
        refs = image_refs(revision["body_markdown"] if revision else "")
        if len(refs) < REQUIRED_IMAGE_COUNT:
            failures.append(f"at least {REQUIRED_IMAGE_COUNT} images required")
        else:
            asset_root = (self.path.parent / "assets").resolve()
            asset_hashes: list[str] = []
            for ref in refs[:REQUIRED_IMAGE_COUNT]:
                candidate = (asset_root / Path(ref).name).resolve()
                if candidate.parent != asset_root or not candidate.is_file():
                    failures.append("published image asset is missing")
                    break
                asset_hashes.append(hashlib.sha256(candidate.read_bytes()).hexdigest())
            if len(asset_hashes) == REQUIRED_IMAGE_COUNT and len(set(asset_hashes)) != REQUIRED_IMAGE_COUNT:
                failures.append("published image assets must be distinct")
        if failures:
            raise PublishGateError("; ".join(failures))
        published_at = now()
        self.db.execute("UPDATE articles SET status='PUBLISHED',published_revision_id=?,published_at=? WHERE id=?", (revision_id, published_at, article_id))
        self.db.commit()
        return self.article(article_id)

    def backfill_required_images(self, article_id: str, assets: list[dict[str, Any]]) -> dict[str, Any]:
        """Add verified image references as a new revision without rewriting prose."""
        article = self.article(article_id)
        old_revision_id = article["current_revision_id"]
        old_revision = self.db.execute("SELECT * FROM revisions WHERE id=?", (old_revision_id,)).fetchone()
        if not old_revision:
            raise PublishGateError("article revision not found")
        paths = []
        asset_root = (self.path.parent / "assets").resolve()
        asset_hashes: list[str] = []
        for asset in assets:
            path = str(asset.get("path") or "")
            if not re.fullmatch(r"/blog/assets/[A-Za-z0-9._-]+", path):
                raise PublishGateError("backfill image asset path is invalid")
            candidate = (self.path.parent / "assets" / Path(path).name).resolve()
            if candidate.parent != asset_root or not candidate.is_file():
                raise PublishGateError("backfill image asset file is missing")
            if path not in paths:
                paths.append(path)
                asset_hashes.append(hashlib.sha256(candidate.read_bytes()).hexdigest())
        if len(paths) < REQUIRED_IMAGE_COUNT:
            raise PublishGateError(f"backfill requires {REQUIRED_IMAGE_COUNT} image assets")
        if len(set(asset_hashes[:REQUIRED_IMAGE_COUNT])) < REQUIRED_IMAGE_COUNT:
            raise PublishGateError("backfill image assets must be distinct")
        selected_assets = [asset for asset in assets if asset.get("path") in paths]
        body = place_image_refs(old_revision["body_markdown"], selected_assets, article["title"])
        if body == old_revision["body_markdown"]:
            return article
        digest = hashlib.sha256(body.encode()).hexdigest()
        with self._lock, self.db:
            version_row = self.db.execute("SELECT COALESCE(MAX(version), 0) AS version FROM revisions WHERE article_id=?", (article_id,)).fetchone()
            revision_id = "rev_" + uuid.uuid4().hex[:20]
            version = int(version_row["version"]) + 1
            self.db.execute(
                "INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
                (revision_id, article_id, version, body, render_safe(body), digest, now()),
            )
            for claim in self.db.execute("SELECT * FROM claims WHERE revision_id=?", (old_revision_id,)).fetchall():
                self.db.execute(
                    "INSERT INTO claims VALUES(?,?,?,?,?,?)",
                    ("clm_" + uuid.uuid4().hex[:20], revision_id, claim["claim_text"], claim["source_id"], claim["verification_status"], claim["checked_at"]),
                )
            for review in self.db.execute("SELECT * FROM review_results WHERE revision_id=?", (old_revision_id,)).fetchall():
                reason = digest if review["gate"] == "original-low-risk" else review["reason"]
                self.db.execute(
                    "INSERT INTO review_results VALUES(?,?,?,?,?,?)",
                    ("review_" + uuid.uuid4().hex[:20], revision_id, review["gate"], review["verdict"], reason, review["created_at"]),
                )
            hashes = asset_hashes
            self.db.execute(
                "INSERT INTO review_results VALUES(?,?,?,?,?,?)",
                ("review_" + uuid.uuid4().hex[:20], revision_id, "image", "PASS", "backfill image hashes=" + ",".join(hashes), now()),
            )
            published_revision_id = revision_id if article["published_revision_id"] else None
            self.db.execute(
                "UPDATE articles SET current_revision_id=?, published_revision_id=COALESCE(?, published_revision_id) WHERE id=?",
                (revision_id, published_revision_id, article_id),
            )
        return self.article(article_id)

    @staticmethod
    def _public_rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        items = [dict(row) for row in rows]
        for item in items:
            item["rendered_safe_html"] = render_safe(item["body_markdown"])
        return items

    def published_count_since(self, start_utc: str) -> int:
        row = self.db.execute(
            "SELECT COUNT(*) AS count FROM articles WHERE status='PUBLISHED' AND published_at>=?",
            (start_utc,),
        ).fetchone()
        return int(row["count"])

    def article(self, article_id: str) -> dict[str, Any]:
        row = self.db.execute("SELECT a.*,c.name AS category_name FROM articles a JOIN categories c ON c.id=a.category_id WHERE a.id=? OR a.slug=?", (article_id, article_id)).fetchone()
        if not row:
            raise PublishGateError("article not found")
        return dict(row)

    def published(self, slug: str | None = None, category: str | None = None) -> list[dict[str, Any]]:
        if slug:
            rows = self.db.execute("SELECT a.*,c.name AS category_name,r.body_markdown,r.rendered_safe_html FROM articles a JOIN categories c ON c.id=a.category_id JOIN revisions r ON r.id=a.published_revision_id WHERE a.status='PUBLISHED' AND a.slug=?", (slug,)).fetchall()
        elif category:
            rows = self.db.execute("SELECT a.*,c.name AS category_name,r.body_markdown,r.rendered_safe_html FROM articles a JOIN categories c ON c.id=a.category_id JOIN revisions r ON r.id=a.published_revision_id WHERE a.status='PUBLISHED' AND c.slug=? ORDER BY a.published_at DESC", (category,)).fetchall()
        else:
            rows = self.db.execute("SELECT a.*,c.name AS category_name,r.body_markdown,r.rendered_safe_html FROM articles a JOIN categories c ON c.id=a.category_id JOIN revisions r ON r.id=a.published_revision_id WHERE a.status='PUBLISHED' ORDER BY a.published_at DESC").fetchall()
        return self._public_rows(rows)

    def search(self, query: str) -> list[dict[str, Any]]:
        value = "%" + query.replace("%", "").replace("_", "")[:80] + "%"
        rows = self.db.execute("SELECT a.*,c.name AS category_name,r.body_markdown,r.rendered_safe_html FROM articles a JOIN categories c ON c.id=a.category_id JOIN revisions r ON r.id=a.published_revision_id WHERE a.status='PUBLISHED' AND (a.title LIKE ? OR a.summary LIKE ? OR r.body_markdown LIKE ?) ORDER BY a.published_at DESC", (value, value, value)).fetchall()
        return self._public_rows(rows)
