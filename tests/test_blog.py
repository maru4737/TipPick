from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.blog.store import BlogStore, PublishGateError, image_refs, place_image_refs, render_safe
from src.blog.server import article_card, page, public_url


class BlogTests(unittest.TestCase):
    @staticmethod
    def _write_images(root: Path, names=('one.svg', 'two.svg')) -> None:
        assets = root / 'assets'
        assets.mkdir(parents=True, exist_ok=True)
        for name in names:
            marker = 'one' if name.startswith('one') else 'two'
            (assets / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg"><title>{marker}</title></svg>', encoding='utf-8')

    def test_nginx_root_redirects_to_blog_without_replacing_other_routes(self) -> None:
        config = Path(__file__).parents[1] / "ops/nginx/blog-location.conf"
        text = config.read_text()
        self.assertIn("location = / {\n    return 301 /blog/;\n}", text)
        self.assertIn("location /blog/ {", text)
        self.assertNotIn("location = /samsam", text)

    def test_blog_prefix_keeps_links_under_blog(self) -> None:
        self.assertEqual(public_url("/blog", "/"), "/blog/")
        self.assertEqual(public_url("/blog", "/search"), "/blog/search")
        self.assertEqual(public_url("", "/tips/x"), "/tips/x")

    def test_publish_gate_requires_evidence_and_review(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_images(root)
            store = BlogStore(root / "blog.sqlite3")
            article = store.create_draft("safe-tip", "life", "안전한 팁", "요약", "![첫 이미지](/blog/assets/one.svg)\n\n![둘 이미지](/blog/assets/two.svg)\n\n## 단계\n공식 자료를 확인합니다.")
            with self.assertRaises(PublishGateError):
                store.publish(article["id"])
            source = store.add_source(article["id"], "https://example.com/official", "공식 기관", True)
            store.add_claim(article["id"], "공식 자료를 확인한다", source, True)
            with self.assertRaises(PublishGateError):
                store.publish(article["id"])
            store.add_review(article["id"], "content", "PASS", "claims and source checked")
            published = store.publish(article["id"])
            self.assertEqual(published["status"], "PUBLISHED")
            self.assertEqual(len(store.search("안전한")), 1)
            store.close()

    def test_sanitized_render_does_not_emit_raw_html(self) -> None:
        rendered = render_safe("<script>alert(1)</script>\n\n# 제목")
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)

    def test_article_image_keeps_accessible_alt_without_visible_caption(self) -> None:
        rendered = render_safe("![정리함에 우편물을 나누어 넣는 모습](/blog/assets/example.svg)")
        self.assertIn('alt="정리함에 우편물을 나누어 넣는 모습"', rendered)
        self.assertNotIn("<figcaption>", rendered)

    def test_code_fence_is_readable_and_safe(self) -> None:
        rendered = render_safe("```python\nprint('<safe>')\n```")
        self.assertIn('<pre style=', rendered)
        self.assertIn('<code class="language-python">', rendered)
        self.assertIn("print(&#x27;&lt;safe&gt;&#x27;)", rendered)

    def test_article_image_is_bounded_and_responsive(self) -> None:
        rendered = page("이미지 글", render_safe("![대표 이미지](/blog/assets/example.svg)"), "/blog").decode()
        self.assertIn('.article-image{display:block;width:100%;max-width:100%', rendered)
        self.assertIn('height:auto;max-height:min(70vh,630px)', rendered)
        self.assertIn('<img src="/blog/assets/example.svg"', rendered)

    def test_public_rows_use_current_safe_renderer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_images(root)
            store = BlogStore(root / "blog.sqlite3")
            article = store.create_draft("code-tip", "pc", "코드 팁", "요약", "![첫 이미지](/blog/assets/one.svg)\n\n![둘 이미지](/blog/assets/two.svg)\n\n```python\nprint('ok')\n```")
            source = store.add_source(article["id"], "https://example.com/official", "공식 기관", True)
            store.add_claim(article["id"], "코드 팁", source, True)
            store.add_review(article["id"], "content", "PASS", "checked")
            store.publish(article["id"])
            self.assertIn("<pre style=", store.published()[0]["rendered_safe_html"])
            store.close()

    def test_draft_is_not_public(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = BlogStore(Path(td) / "blog.sqlite3")
            store.create_draft("draft", "pc", "초안", "초안", "본문")
            self.assertEqual(store.published(), [])
            store.close()

    def test_search_reference_can_save_draft_but_not_auto_publish(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = BlogStore(Path(td) / "blog.sqlite3")
            article = store.save_reviewed_draft(
                "search-tip",
                {
                    "title": "사용자 정리 오늘팁",
                    "summary": "검색 결과를 바탕으로 다시 쓴 경험형 팁",
                    "body_markdown": "작은 구역부터 정리하는 방법을 소개합니다.\n\n" * 20,
                    "claims": [{"text": f"검색 팁 {i}", "source_url": "https://community.example/tip"} for i in range(3)],
                },
                {"url": "https://community.example/tip", "publisher": "community.example", "use_allowed": False, "source_type": "search"},
                "cmd-search-tip",
            )
            store.add_review(article["id"], "content", "PASS", "checked")
            with self.assertRaises(PublishGateError):
                store.publish(article["id"])
            self.assertEqual(store.article(article["id"])["status"], "DRAFT")
            store.close()

    def test_reviewed_lifestyle_draft_keeps_life_category(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = BlogStore(Path(td) / "blog.sqlite3")
            article = store.save_reviewed_draft(
                "life-tip",
                {
                    "title": "냉장고 식품 보관 오늘팁",
                    "summary": "식재료를 나누어 보관하는 생활 팁",
                    "body_markdown": "냉장고에 넣기 전 표시사항을 확인합니다.\n\n" * 20,
                    "claims": [{"text": f"보관 팁 {i}", "source_url": "https://foodsafety.example/tip"} for i in range(3)],
                },
                {"url": "https://foodsafety.example/tip", "publisher": "식품안전나라", "use_allowed": False, "source_type": "official"},
                "cmd-life-tip",
                category="life",
            )
            self.assertEqual(article["category_name"], "생활")
            store.close()

    def test_blog_page_has_mobile_layout(self) -> None:
        rendered = page("홈", "<article><h1>테스트</h1></article>", "/blog").decode()
        self.assertIn('name="viewport"', rendered)
        self.assertIn('class="site-shell"', rendered)
        self.assertIn('@media(max-width:560px)', rendered)
        self.assertIn('class="search-form"', rendered)
        self.assertIn('class="sidebar"', rendered)
        self.assertIn('/blog/category/life', rendered)
        self.assertIn('카테고리', rendered)
        self.assertIn('href="/samsam"', rendered)
        self.assertIn('@media(max-width:820px)', rendered)
        self.assertIn('꿀통', rendered)
        self.assertIn('오늘팁', rendered)
        self.assertNotIn('개꿀팁', rendered)
        self.assertNotIn('출처·검증일을 확인한 글만 공개합니다.', rendered)

    def test_blog_page_includes_adsense_script_once(self) -> None:
        rendered = page("홈", "<article><h1>테스트</h1></article>", "/blog").decode()
        script = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1828337756521770'
        self.assertEqual(rendered.count(script), 1)
        self.assertIn('crossorigin="anonymous"', rendered)
        self.assertLess(rendered.index(script), rendered.index('</head>'))

    def test_adsense_script_is_not_added_to_control_page(self) -> None:
        from src.control.server import WEB_HTML

        self.assertNotIn('ca-pub-1828337756521770', WEB_HTML)

    def test_post_card_is_whole_clickable_without_internal_jargon(self) -> None:
        card = article_card(
            {
                "slug": "sample-tip",
                "title": "샘플 오늘팁",
                "summary": "바로 써먹는 요약",
                "published_at": "2026-12-11T00:00:00+09:00",
                "body_markdown": "본문",
                "category_name": "PC",
            },
            "/blog",
        )
        self.assertIn('class="post-card-link"', card)
        self.assertIn('href="/blog/tips/sample-tip"', card)
        self.assertIn("샘플 오늘팁", card)
        self.assertNotIn(">PC<", card)
        self.assertNotIn("본문 읽기", card)

    def test_category_queries_include_only_published_articles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write_images(root)
            store = BlogStore(root / "blog.sqlite3")
            article = store.create_draft("life-one", "life", "생활 글", "요약", "![첫 이미지](/blog/assets/one.svg)\n\n![둘 이미지](/blog/assets/two.svg)\n\n본문")
            source = store.add_source(article["id"], "https://example.com/life", "공식 기관", True)
            store.add_claim(article["id"], "생활 주장", source, True)
            store.add_review(article["id"], "content", "PASS", "checked")
            store.publish(article["id"])
            self.assertEqual(store.category("life")["published_count"], 1)
            self.assertEqual([x["slug"] for x in store.published(category="life")], ["life-one"])
            self.assertEqual(store.category("pc")["published_count"], 0)
            store.close()

    def test_publish_requires_two_real_images(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = BlogStore(Path(td) / "blog.sqlite3")
            article = store.create_draft("no-image", "life", "이미지 없는 글", "요약", "본문")
            store.add_review(article["id"], "content", "PASS", "checked")
            with self.assertRaises(PublishGateError):
                store.publish(article["id"])
            store.close()

    def test_backfill_images_creates_new_revision_and_keeps_article_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = BlogStore(root / "blog.sqlite3")
            article = store.create_draft("backfill", "life", "보강할 글", "요약", "본문")
            (root / "assets").mkdir(parents=True, exist_ok=True)
            first = root / "assets" / "one.svg"
            second = root / "assets" / "two.svg"
            first.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle cx="1" cy="1" r="1"/></svg>', encoding='utf-8')
            second.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle cx="2" cy="2" r="1"/></svg>', encoding='utf-8')
            import hashlib
            assets = [
                {"path": "/blog/assets/one.svg", "alt": "첫 장면", "sha256": hashlib.sha256(first.read_bytes()).hexdigest()},
                {"path": "/blog/assets/two.svg", "alt": "둘 장면", "sha256": hashlib.sha256(second.read_bytes()).hexdigest()},
            ]
            updated = store.backfill_required_images(article["id"], assets)
            revision = store.db.execute("SELECT * FROM revisions WHERE id=?", (updated["current_revision_id"],)).fetchone()
            self.assertEqual(revision["version"], 2)
            self.assertEqual(revision["body_markdown"].count("/blog/assets/"), 2)
            self.assertEqual(updated["status"], "DRAFT")
            store.close()

    def test_images_are_inserted_between_related_prose_sections(self) -> None:
        body = "소개 문단입니다.\n\n## 왜 도움이 될까요\n첫 번째 설명입니다.\n\n## 이렇게 해보세요\n단계 설명입니다.\n\n마무리 문단입니다."
        placed = place_image_refs(body, [
            {"path": "/blog/assets/one.svg", "alt": "첫 장면"},
            {"path": "/blog/assets/two.svg", "alt": "둘 장면"},
        ], "테스트")
        self.assertEqual(image_refs(placed), ["/blog/assets/one.svg", "/blog/assets/two.svg"])
        self.assertGreater(placed.index("/blog/assets/one.svg"), placed.index("소개 문단입니다."))
        self.assertGreater(placed.index("## 이렇게 해보세요"), placed.index("/blog/assets/one.svg"))
        self.assertLess(placed.index("/blog/assets/two.svg"), placed.index("## 이렇게 해보세요"))

    def test_backfill_rejects_duplicate_image_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = BlogStore(root / "blog.sqlite3")
            article = store.create_draft("duplicate-images", "life", "중복 이미지", "요약", "소개\n\n단계\n\n마무리")
            (root / "assets").mkdir(parents=True, exist_ok=True)
            first = root / "assets" / "one.svg"
            second = root / "assets" / "two.svg"
            first.write_bytes(b"same-image")
            second.write_bytes(b"same-image")
            digest = __import__('hashlib').sha256(first.read_bytes()).hexdigest()
            with self.assertRaises(PublishGateError):
                store.backfill_required_images(article["id"], [
                    {"path": "/blog/assets/one.svg", "alt": "첫 장면", "sha256": digest},
                    {"path": "/blog/assets/two.svg", "alt": "둘 장면", "sha256": digest},
                ])
            store.close()


if __name__ == "__main__":
    unittest.main()
