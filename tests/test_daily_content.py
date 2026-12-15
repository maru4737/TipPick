import unittest

from src.control.daily_content import build_payload


class DailyContentRequestTests(unittest.TestCase):
    def test_payload_targets_pm_and_is_idempotent_by_kst_day(self) -> None:
        first = build_payload("2026-12-13")
        second = build_payload("2026-12-13")
        self.assertEqual(first, second)
        self.assertEqual(first["clientRequestId"], "cron-daily-content-2026-12-13")
        self.assertEqual(first["targetTeam"], "pm")
        self.assertEqual(first["requestKind"], "content_run")
        self.assertIn("일상", first["text"])
        self.assertIn("컴퓨터·개발 주제는 제외", first["text"])
        self.assertIn("실제 관련 상황", first["text"])
        self.assertIn("이미지 안에 글자", first["text"])
        self.assertIn("캡션", first["text"])

    def test_different_days_create_independent_requests(self) -> None:
        self.assertNotEqual(build_payload("2026-12-13")["clientRequestId"], build_payload("2026-12-14")["clientRequestId"])


if __name__ == "__main__":
    unittest.main()
