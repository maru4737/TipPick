from __future__ import annotations

import html
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .store import BlogStore

ADSENSE_SCRIPT = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?'
                  'client=ca-pub-1828337756521770" crossorigin="anonymous"></script>')


def public_url(base_path: str, path: str = "/") -> str:
    base = base_path.rstrip("/")
    if not path.startswith("/"):
        path = "/" + path
    return (base + path) if base else path


def readable_date(value: str | None) -> str:
    return value[:10].replace("-", ".") if value else "최근"


def reading_minutes(article: dict) -> int:
    body = article.get("body_markdown", "")
    return max(1, round(len(body) / 420))


def article_card(article: dict, base_path: str) -> str:
    href = html.escape(public_url(base_path, "/tips/" + article["slug"]))
    date = html.escape(readable_date(article.get("published_at")))
    minutes = reading_minutes(article)
    title = html.escape(article["title"])
    return (f'<a class="post-card-link" href="{href}" aria-label="{title} 읽기" '
            f'style="display:block;color:inherit;text-decoration:none">'
            f'<article class="post-card"><div class="post-card-top">'
            f'<span class="post-date">{date} · {minutes}분 읽기</span></div>'
            f'<h2>{title}</h2>'
            f'<p class="summary">{html.escape(article["summary"])}</p></article></a>')


def category_sidebar(categories: list[dict], base_path: str) -> str:
    items = []
    for category in categories:
        slug = html.escape(str(category.get("slug", "")))
        name = html.escape(str(category.get("name", "카테고리")))
        count = int(category.get("published_count", 0) or 0)
        items.append(
            f'<a class="category-link" href="{html.escape(public_url(base_path, "/category/" + slug))}">'
            f'<span>{name}</span><span class="category-count">{count}</span></a>'
        )
    return ('<section class="side-card category-card"><p class="eyebrow">BROWSE</p>'
            '<h2>카테고리</h2><nav class="category-links" aria-label="카테고리 목록">'
            + ''.join(items) + '</nav></section>')


def article_body_without_duplicate_title(article: dict) -> str:
    body = article["rendered_safe_html"]
    heading = f'<h1>{html.escape(article["title"])}</h1>'
    return body[len(heading):] if body.startswith(heading) else body


def page(title: str, content: str, base_path: str = "", categories: list[dict] | None = None) -> bytes:
    home = public_url(base_path)
    search = public_url(base_path, "/search")
    game = "/samsam"
    category_data = categories if categories is not None else [
        {"slug": "life", "name": "생활", "published_count": 0},
        {"slug": "pc", "name": "PC", "published_count": 0},
        {"slug": "mobile", "name": "모바일", "published_count": 0},
    ]
    categories_markup = category_sidebar(category_data, base_path)
    content = ('<style>'
               '.brand-block{align-items:flex-start}.brand-mark{margin-top:2px;flex:0 0 44px}'
               '.brand-copy{line-height:1.25}'
               'body{background:#f7f3ed;color:#292723}'
               '.site-header{background:rgba(247,243,237,.95);border-bottom:1px solid #e0d8cc}'
               '.brand-mark{background:#285c4d;box-shadow:none;border-radius:10px}'
               '.intro{background:#efe5d4;border-color:#dfd1bd;border-radius:12px;box-shadow:none}'
               '.intro h1,.section-heading h2,.article-card>h1{font-family:"Noto Serif KR","Apple SD Gothic Neo",serif}'
               'article,.side-card{border-color:#e0d8cc;border-radius:10px;box-shadow:none}'
               '.post-card:hover{transform:translateY(-1px);border-color:#b9aa96;box-shadow:0 5px 0 rgba(74,58,38,.08)}'
               '.game-card{background:#fbf0df}'
               '.category-card{background:#fffdf9}.category-links{display:grid;gap:5px;margin-top:13px}.category-link{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:9px 10px;border-radius:8px;text-decoration:none;color:var(--ink);font-size:14px}.category-link:hover{background:#f0e9de;color:#285c4d}.category-count{min-width:24px;text-align:center;color:var(--muted);font-size:12px}'
               '.article-image{display:block;width:100%;max-width:100%;margin:24px 0;overflow:hidden;border:1px solid var(--line);border-radius:14px;background:#f7f3ed}.article-image img{display:block;width:100%;max-width:100%;height:auto;max-height:min(70vh,630px);object-fit:contain;margin:0 auto}.article-image figcaption{padding:8px 12px;color:var(--muted);font-size:13px;line-height:1.5}'
               '.site-footer{border-color:#e0d8cc}'
               '</style>' + content)
    return (f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#1e806b"><title>{html.escape(title)} · 꿀통</title><meta name="description" content="오늘 바로 써먹는 생활·PC·모바일 팁"><link rel="canonical" href="{html.escape(home)}"><style>
:root{{color-scheme:light;--ink:#172033;--muted:#667085;--line:#e4e9ef;--canvas:#f5f7f6;--surface:#fff;--mint:#1e806b;--mint-dark:#145b4d;--coral:#ef8d68;--shadow:0 18px 45px rgba(23,32,51,.07)}}
*{{box-sizing:border-box}}html{{overflow-x:hidden;scroll-behavior:smooth}}body{{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.7 system-ui,-apple-system,BlinkMacSystemFont,"Noto Sans KR",sans-serif;-webkit-font-smoothing:antialiased}}a{{color:inherit}}.site-shell{{width:min(100% - 40px,1160px);margin:0 auto;padding:12px 0 42px}}.site-header{{position:sticky;top:0;z-index:5;display:grid;gap:18px;margin-bottom:28px;padding:16px 0 14px;background:rgba(245,247,246,.92);backdrop-filter:blur(12px)}}.topbar{{display:flex;align-items:center;justify-content:space-between;gap:20px}}.brand-block{{display:flex;align-items:center;gap:12px;text-decoration:none}}.brand-mark{{display:grid;place-items:center;width:44px;height:44px;border-radius:14px;background:var(--mint);color:#fff;font-weight:800;letter-spacing:-.08em;box-shadow:0 8px 20px rgba(30,128,107,.24)}}.brand{{font-size:24px;font-weight:800;letter-spacing:-.04em}}.brand-subtitle{{margin:1px 0 0;color:var(--muted);font-size:13px}}.search-form{{display:flex;gap:8px;max-width:360px;width:100%}}input,button{{min-height:46px;padding:10px 14px;border:1px solid #cfd8df;border-radius:12px;font:inherit}}input{{background:var(--surface);color:var(--ink)}}input:focus,button:focus,a:focus{{outline:3px solid rgba(239,141,104,.38);outline-offset:2px}}.search-form input{{min-width:0;flex:1}}button,.button{{border:0;background:var(--mint);color:#fff;cursor:pointer;text-decoration:none;font-weight:700}}button:hover,.button:hover{{background:var(--mint-dark)}}.site-nav{{display:flex;align-items:center;gap:18px;border-top:1px solid var(--line);padding-top:13px;color:var(--muted);font-size:14px}}.site-nav a{{text-decoration:none}}.site-nav a:hover{{color:var(--mint-dark)}}.layout{{display:grid;grid-template-columns:minmax(0,1fr) 290px;gap:24px;align-items:start}}.content{{display:grid;gap:18px;min-width:0}}.intro{{padding:30px 32px;background:linear-gradient(135deg,#e6f4ee 0%,#fff 70%);border:1px solid #d6ebe1;border-radius:22px;box-shadow:var(--shadow)}}.eyebrow{{margin:0 0 8px;color:var(--mint);font-size:12px;font-weight:800;letter-spacing:.12em}}.intro h1{{margin:0;font-size:clamp(28px,4vw,42px);line-height:1.2;letter-spacing:-.06em}}.intro p{{margin:10px 0 0;color:var(--muted);max-width:640px}}.section-heading{{display:flex;align-items:end;justify-content:space-between;gap:12px;margin:6px 2px 0}}.section-heading h2{{margin:0;font-size:20px;letter-spacing:-.04em}}.section-heading p{{margin:0;color:var(--muted);font-size:13px}}article{{background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:22px 24px;overflow-wrap:anywhere;box-shadow:0 8px 25px rgba(23,32,51,.035)}}article h1,article h2{{line-height:1.3;overflow-wrap:anywhere;letter-spacing:-.045em}}article h2{{margin:0 0 8px;font-size:22px}}article h2 a{{text-decoration:none}}article h2 a:hover{{color:var(--mint-dark)}}article p{{margin:8px 0}}article .summary{{color:var(--muted)}}.post-card{{transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}}.post-card:hover{{transform:translateY(-2px);border-color:#bfddd3;box-shadow:0 14px 30px rgba(23,32,51,.08)}}.post-card-top{{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px}}.post-tag{{display:inline-flex;padding:4px 9px;border-radius:999px;background:#e7f4ee;color:var(--mint-dark);font-size:12px;font-weight:800}}.post-date{{color:var(--muted);font-size:13px}}.read-link{{display:inline-flex;margin-top:10px;color:var(--mint-dark);font-size:14px;font-weight:800;text-decoration:none}}.read-link:hover{{text-decoration:underline}}.article-card{{padding:30px 34px}}.back-link{{display:inline-flex;margin-bottom:20px;color:var(--muted);font-size:14px;text-decoration:none}}.back-link:hover{{color:var(--mint-dark)}}.article-card>h1{{margin:0;font-size:clamp(30px,4vw,46px);line-height:1.2}}.article-card>.summary{{margin-top:14px;font-size:18px;color:var(--muted)}}.article-meta,.published-at{{color:var(--muted);font-size:13px}}.article-meta{{margin:14px 0 0}}article .article-body{{margin-top:28px;padding-top:24px;border-top:1px solid var(--line);font-size:17px;line-height:1.9}}article .article-body h1,article .article-body h2,article .article-body h3{{margin-top:1.4em}}.sidebar{{display:grid;gap:16px;position:sticky;top:18px}}.side-card{{padding:22px;background:var(--surface);border:1px solid var(--line);border-radius:18px;box-shadow:0 8px 25px rgba(23,32,51,.035)}}.side-card h2{{margin:0 0 7px;font-size:18px;letter-spacing:-.04em}}.side-card p{{margin:0;color:var(--muted);font-size:14px}}.game-card{{background:linear-gradient(145deg,#fff6ed,#fff)}}.game-card .eyebrow{{color:#c56443}}.side-link{{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:18px;padding:11px 13px;border-radius:11px;background:var(--ink);color:#fff;text-decoration:none;font-weight:700;font-size:14px}}.side-link:hover{{background:var(--mint-dark)}}.side-list{{display:grid;gap:8px;margin:14px 0 0;padding:0;list-style:none;color:var(--muted);font-size:14px}}.category-pills{{display:flex;flex-wrap:wrap;gap:7px;margin-top:14px}}.category-pill{{padding:5px 9px;border:1px solid var(--line);border-radius:999px;color:var(--muted);font-size:13px}}.not-found{{text-align:center;padding:54px 24px}}.not-found h1{{margin:0 0 8px;font-size:38px}}.not-found p{{color:var(--muted)}}.site-footer{{margin-top:34px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}}.empty{{color:var(--muted)}}hr{{display:none}}@media(max-width:820px){{.site-shell{{width:min(100% - 28px,680px);padding-top:8px}}.topbar{{align-items:flex-start;flex-direction:column}}.search-form{{max-width:none}}.layout{{grid-template-columns:1fr}}.sidebar{{position:static;grid-template-columns:repeat(2,minmax(0,1fr))}}}}@media(max-width:560px){{.site-shell{{width:min(100% - 24px,520px);padding:4px 0 28px}}.site-header{{gap:14px;margin-bottom:20px;padding:12px 0 10px}}.brand{{font-size:22px}}.brand-subtitle{{font-size:12px}}.site-nav{{gap:13px;overflow-x:auto;white-space:nowrap;padding-bottom:2px}}.intro{{padding:22px 20px;border-radius:18px}}.intro h1{{font-size:30px}}article{{padding:18px 16px;border-radius:15px}}article h2{{font-size:20px}}.post-card-top{{align-items:flex-start;flex-direction:column;gap:5px}}.article-card{{padding:22px 18px}}.article-card>h1{{font-size:31px}}.article-card>.summary{{font-size:16px}}article .article-body{{font-size:16px;line-height:1.8}}.sidebar{{grid-template-columns:1fr}}.side-card{{padding:18px}}.section-heading{{align-items:flex-start;flex-direction:column;gap:2px}}}}
</style>{ADSENSE_SCRIPT}</head><body><main class="site-shell"><header class="site-header"><div class="topbar"><a class="brand-block" href="{html.escape(home)}" aria-label="꿀통 홈"><span class="brand-mark" aria-hidden="true"><svg class="brand-jar" viewBox="0 0 44 44" role="img" aria-label="꿀통"><path d="M14 12h16v4H14z" fill="#fff3b0"/><path d="M12 16h20v4H12z" fill="#f4a261"/><rect x="11" y="19" width="22" height="16" rx="5" fill="#ffd166"/><path d="M14 22h16v3H14z" fill="#f4a261"/><circle cx="27" cy="29" r="2" fill="#fff3b0"/><path d="M34 28c3 1 3 4 0 5-2-1-2-3 0-5z" fill="#ffd166"/></svg></span><span class="brand-copy" style="display:grid;gap:5px"><span class="brand">꿀통</span><span class="brand-subtitle" style="display:block;margin-top:0">가볍게 읽고 바로 써먹는 오늘팁</span></span></a><form class="search-form" action="{html.escape(search)}" role="search"><input name="q" placeholder="오늘 필요한 팁 검색" maxlength="80" aria-label="검색어"><button type="submit">검색</button></form></div><nav class="site-nav" aria-label="주요 메뉴"><a href="{html.escape(home)}">오늘팁</a><a href="{html.escape(public_url(base_path, '/search'))}">전체 글 찾기</a><a href="{game}">삼삼오오 게임</a></nav></header><div class="layout"><section class="content">{content}</section><aside class="sidebar" aria-label="사이드바">{categories_markup}<section class="side-card game-card"><p class="eyebrow">SAM SAM OO</p><h2>삼삼오오 게임</h2><p>잠깐 쉬어가며 가볍게 즐기는 게임을 바로 열어보세요.</p><a class="side-link" href="{game}">게임 열기</a></section><section class="side-card"><p class="eyebrow">꿀통 안내</p><h2>오늘팁 사용법</h2><p>짧게 읽고, 필요한 단계만 골라 바로 적용해보세요.</p><ul class="side-list"><li>생활 · PC · 모바일</li><li>검색으로 원하는 글 찾기</li></ul></section></aside></div><footer class="site-footer">꿀통 · 오늘 바로 써먹는 정보</footer></main></body></html>""").encode()


class BlogHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): return

    @property
    def store(self) -> BlogStore:
        return self.server.store  # type: ignore[attr-defined]

    @property
    def base_path(self) -> str:
        return self.server.base_path  # type: ignore[attr-defined]

    def route_path(self, raw_path: str) -> str | None:
        base = self.base_path.rstrip("/")
        if not base:
            return raw_path
        if raw_path == base or raw_path == base + "/":
            return "/"
        if raw_path.startswith(base + "/"):
            return raw_path[len(base):] or "/"
        return None

    def send_html(self, status: int, data: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_asset(self, path: Path) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = self.route_path(parsed.path)
        categories = self.store.categories()
        if path is None:
            self.send_html(404, page("404", "<h1>404</h1>", self.base_path, categories))
        elif path == "/health/live":
            self.send_html(200, b'{"status":"alive"}')
        elif path.startswith("/assets/"):
            name = path.split("/", 2)[2]
            candidate = (self.server.asset_root / name).resolve()  # type: ignore[attr-defined]
            if candidate.parent != self.server.asset_root.resolve() or not candidate.is_file():  # type: ignore[attr-defined]
                self.send_html(404, page("없음", "<h1>이미지를 찾을 수 없어요</h1>", self.base_path, categories))
            else:
                self.send_asset(candidate)
        elif path == "/":
            cards = "".join(article_card(x, self.base_path) for x in self.store.published())
            home_content = '<section class="intro"><p class="eyebrow">TODAY TIP</p><h1>오늘 바로 써먹는 팁</h1><p>생활 속 작은 문제부터 PC·모바일 사용법까지, 필요한 정보만 가볍게 모았습니다.</p></section><div class="section-heading"><h2>새로 올라온 글</h2><p>읽고 바로 적용해보세요</p></div>' + (cards or '<p class="empty">아직 공개된 글이 없습니다.</p>')
            self.send_html(200, page("오늘팁", home_content, self.base_path, categories))
        elif path == "/search":
            query = parse_qs(parsed.query).get("q", [""])[0]
            results = self.store.search(query) if query.strip() else []
            cards = "".join(article_card(x, self.base_path) for x in results)
            search_content = f'<section class="intro"><p class="eyebrow">SEARCH</p><h1>검색 결과</h1><p>{html.escape(query) if query else "필요한 팁을 찾아보세요."}</p></section>' + (cards or '<article class="not-found"><h1>찾는 글이 없어요</h1><p>다른 검색어로 다시 찾아보세요.</p></article>')
            self.send_html(200, page("검색", search_content, self.base_path, categories))
        elif path.startswith("/category/"):
            slug = path.split("/", 2)[2].strip("/")
            category = self.store.category(slug)
            if not category:
                not_found = '<article class="not-found"><p class="eyebrow">404</p><h1>카테고리를 찾을 수 없어요</h1><p>다른 카테고리를 선택해보세요.</p></article>'
                self.send_html(404, page("없음", not_found, self.base_path, categories))
            else:
                cards = "".join(article_card(x, self.base_path) for x in self.store.published(category=slug))
                category_content = f'<section class="intro"><p class="eyebrow">CATEGORY</p><h1>{html.escape(category["name"])} 팁</h1><p>{int(category.get("published_count", 0))}개의 공개 글을 모아봤어요.</p></section>' + (cards or '<p class="empty">이 카테고리에는 아직 공개된 글이 없습니다.</p>')
                self.send_html(200, page(category["name"], category_content, self.base_path, categories))
        elif path.startswith("/tips/"):
            slug = path.split("/", 2)[2]
            articles = self.store.published(slug)
            if not articles:
                self.send_html(404, page("없음", '<article class="not-found"><p class="eyebrow">404</p><h1>페이지를 찾을 수 없어요</h1><p>주소를 확인하거나 오늘팁으로 돌아가세요.</p><a class="side-link" href="' + html.escape(public_url(self.base_path)) + '">오늘팁으로 돌아가기</a></article>', self.base_path, categories))
            else:
                x = articles[0]
                meta = f'{html.escape(x.get("category_name") or "오늘팁")} · {html.escape(readable_date(x.get("published_at")))} · {reading_minutes(x)}분 읽기'
                detail = f'<article class="article-card"><a class="back-link" href="{html.escape(public_url(self.base_path))}">오늘팁 목록으로 돌아가기</a><p class="eyebrow">오늘팁 · 읽어보기</p><h1>{html.escape(x["title"])}</h1><p class="summary">{html.escape(x["summary"])}</p><p class="article-meta">{meta}</p><div class="article-body">{article_body_without_duplicate_title(x)}</div><p class="published-at">최초 발행: {html.escape(x["published_at"])}</p></article>'
                self.send_html(200, page(x["title"], detail, self.base_path, categories))
        elif path == "/robots.txt":
            self.send_html(200, b"User-agent: *\nDisallow: /admin\n")
        elif path == "/sitemap.xml":
            urls = "".join(f"<url><loc>{html.escape(public_url(self.base_path, '/tips/' + x['slug']))}</loc></url>" for x in self.store.published())
            self.send_html(200, ('<?xml version="1.0"?><urlset>' + urls + "</urlset>").encode())
        elif path == "/rss.xml":
            items = "".join(f"<item><title>{html.escape(x['title'])}</title><link>{html.escape(public_url(self.base_path, '/tips/' + x['slug']))}</link></item>" for x in self.store.published())
            self.send_html(200, ("<rss><channel><title>꿀통</title>" + items + "</channel></rss>").encode())
        else:
            self.send_html(404, page("404", "<h1>404</h1>", self.base_path, categories))


class BlogServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store, base_path: str = ""):
        self.store = store
        self.base_path = "/" + base_path.strip("/") if base_path.strip("/") else ""
        self.asset_root = Path(store.path).parent / "assets"
        self.asset_root.mkdir(parents=True, exist_ok=True)
        super().__init__(address, BlogHandler)


def serve(db_path: str | Path, host: str = "127.0.0.1", port: int = 8732, base_path: str = ""):
    return BlogServer((host, port), BlogStore(db_path), base_path)
