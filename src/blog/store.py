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
            rendered.append('<figure class="article-image"><img src="' + html.escape(language, quote=True) + '" alt="' + html.escape(body, quote=True) + '" loading="lazy"><figcaption>' + html.escape(body) + '</figcaption></figure>')
            continue
        safe = html.escape(body)
        safe = re.sub(r"^### (.+)$", r"<h3>\1</h3>", safe)
        safe = re.sub(r"^## (.+)$", r"<h2>\1</h2>", safe)
        safe = re.sub(r"^# (.+)$", r"<h1>\1</h1>", safe)
        safe = safe.replace("\n", "<br>")
        rendered.append(safe if safe.startswith("<h") else "<p>" + safe + "</p>")
    return "".join(rendered)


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
        image_asset = draft.get('image_asset') or {}
        image_path = image_asset.get('path')
        if image_path and re.fullmatch(r'/blog/assets/[A-Za-z0-9._-]+', str(image_path)) and f']({image_path})' not in body:
            alt = str(image_asset.get('alt') or draft.get('title') or '본문 이미지')[:200]
            body = f'![{alt}]({image_path})\n\n' + body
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
        if failures:
            raise PublishGateError("; ".join(failures))
        published_at = now()
        self.db.execute("UPDATE articles SET status='PUBLISHED',published_revision_id=?,published_at=? WHERE id=?", (revision_id, published_at, article_id))
        self.db.commit()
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
