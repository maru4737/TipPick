from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.content.pipeline import ContentPolicy, ImageStudio, ImageVersion, daily_idempotency_key, next_daily_run_utc


class ContentImageTests(unittest.TestCase):
    def test_kst_schedule_and_policy_default_off(self) -> None:
        run = next_daily_run_utc(datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(run.isoformat(), "2026-12-09T21:00:00+00:00")
        self.assertEqual(daily_idempotency_key(run.date()), "content:2026-12-09")
        self.assertFalse(ContentPolicy().allows_auto_publish("low", True, True))

    def test_image_qa_requires_independent_reviewer_and_score(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            studio = ImageStudio(Path(td))
            version = studio.make_deterministic_diagram("asset-1", "rev-1", "스마트폰 알림", "design-team")
            self.assertTrue(studio.technical_check(version))
            with self.assertRaises(ValueError):
                studio.independent_review(version, "rev-1", "design-team", {"relevance": 25, "accuracy": 25, "visual": 20, "readability": 15, "rightsSafety": 15}, {x: "PASS" for x in ("relevance", "accuracy", "visual", "readability", "rightsSafety")}, "design-team")
            review = studio.independent_review(version, "rev-1", "image-qa-team", {"relevance": 25, "accuracy": 25, "visual": 20, "readability": 15, "rightsSafety": 15}, {x: "PASS" for x in ("relevance", "accuracy", "visual", "readability", "rightsSafety")}, "design-team")
            self.assertEqual(review.verdict, "APPROVED")
            bad = studio.independent_review(version, "rev-1", "image-qa-team", {"relevance": 20, "accuracy": 10, "visual": 10, "readability": 10, "rightsSafety": 10}, {x: "PASS" for x in ("relevance", "accuracy", "visual", "readability", "rightsSafety")}, "design-team")
            self.assertEqual(bad.verdict, "FIX_REQUIRED")

    def test_technical_image_injection_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            studio = ImageStudio(Path(td))
            version = studio.make_deterministic_diagram("asset-2", "rev-2", "<script>bad</script>", "design-team")
            self.assertTrue(studio.technical_check(version))
            self.assertNotIn(b"<script", version.bytes_data)
            self.assertNotIn(b"<text", version.bytes_data)
            self.assertIn(b"<circle", version.bytes_data)
            self.assertIn(b"<rect", version.bytes_data)

    def test_text_only_svg_is_not_a_situation_illustration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            studio = ImageStudio(Path(td))
            data = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="1200" height="630"/><text>공부 3분</text></svg>'.encode()
            version = ImageVersion("text-only", 1, None, "design-team", "hash", data, "brief", "TECH_CHECK")
            self.assertFalse(studio.technical_check(version))

    def test_situation_illustration_contains_related_scene_shapes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            studio = ImageStudio(Path(td))
            version = studio.make_situation_illustration("study", "rev-1", "공부 마무리 3분", "design-team", scene_index=1)
            self.assertTrue(studio.technical_check(version))
            self.assertNotIn(b"<text", version.bytes_data)
            self.assertGreaterEqual(version.bytes_data.count(b"<circle"), 1)
            self.assertGreaterEqual(version.bytes_data.count(b"<path"), 1)
