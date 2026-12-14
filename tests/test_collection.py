from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.content.collection import SourceCollectionService, due_local_date, scheduled_at_utc
from src.content.sources import fetch_source
from src.control.runner import route_for_team
from src.control.store import ControlStore, utc_now


class FakeRunner:
    def __init__(self, ready: bool = True):
        self.ready = ready

    def status(self):
        return {"ready": self.ready}


class FakeCollectionWorker:
    def __init__(self, ready: bool = True):
        self.runner = FakeRunner(ready)
        self.calls = []

    def invoke(self, team, instruction, context):
        self.calls.append((team, instruction, context))
        return {
            "verdict": "PASS",
            "summary": "오늘 후보를 주제별로 묶었어요.",
            "topics": [{
                "title": "집 안에서 바로 적용하는 정리 습관",
                "summary": "검색 후보를 비교해 생활 분야의 후속 취재 주제로 정리합니다.",
                "category": "생활",
                "sourceIndexes": [1],
                "followUpQuery": "집 정리 작은 습관",
            }],
        }, {"model": "gpt-5.6-sol", "input_tokens": 120, "output_tokens": 40, "seconds": 0.1}


def fake_search(query: str):
    return [{
        "url": "https://example.com/" + query.replace(" ", "-"),
        "title": f"{query} 후보",
        "snippet": "작은 구역부터 정리하면 유지하기 쉽다는 검색 후보 요약입니다.",
    }]


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ControlStore(Path(self.temp.name) / "control.sqlite3")

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_kst_schedule_and_next_run(self):
        before = datetime(2026, 12, 11, 20, 59, tzinfo=timezone.utc)
        after = datetime(2026, 12, 11, 21, 1, tzinfo=timezone.utc)
        self.assertIsNone(due_local_date(before))
        self.assertEqual(due_local_date(after).isoformat(), "2026-12-12")
        self.assertEqual(scheduled_at_utc(after).hour, 21)

    def test_collection_route_is_sol_and_not_a_silent_fallback(self):
        self.assertEqual(route_for_team("collection"), ("gpt-5.6-sol", "high"))

    def test_daily_collection_persists_brief_and_is_idempotent(self):
        worker = FakeCollectionWorker()
        service = SourceCollectionService(self.store, worker, fake_search)
        now = datetime(2026, 12, 11, 22, 0, tzinfo=timezone.utc)
        result = service.run_if_due(now)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["item_count"], 3)
        self.assertEqual(result["brief"]["topics"][0]["title"], "집 안에서 바로 적용하는 정리 습관")
        again = service.run_if_due(now)
        self.assertEqual(again["id"], result["id"])
        self.assertEqual(len(worker.calls), 1)
        self.assertEqual(self.store.daily_model_invocation_count(utc_now()[:10]), 1)

    def test_runner_waiting_resumes_without_duplicate_run(self):
        worker = FakeCollectionWorker(False)
        service = SourceCollectionService(self.store, worker, fake_search)
        now = datetime(2026, 12, 11, 22, 0, tzinfo=timezone.utc)
        waiting = service.run_if_due(now)
        self.assertEqual(waiting["status"], "WAITING_FOR_RUNNER")
        worker.runner.ready = True
        completed = service.run_if_due(now)
        self.assertEqual(completed["status"], "SUCCEEDED")
        self.assertEqual(completed["attempt"], 2)
        self.assertEqual(len(worker.calls), 1)

    def test_content_fetch_reuses_successful_collection(self):
        worker = FakeCollectionWorker()
        service = SourceCollectionService(self.store, worker, fake_search)
        now = datetime(2026, 12, 11, 22, 0, tzinfo=timezone.utc)
        service.run_if_due(now)
        source = fetch_source("작은 정리 습관으로 글을 만들어줘", self.store)
        self.assertEqual(source["source_type"], "precollected")
        self.assertEqual(source["discovery"], "daily-source-collection")
        self.assertEqual(source["use_allowed"], False)
        self.assertTrue(source["collection_run_id"].startswith("collect_"))


if __name__ == "__main__":
    unittest.main()
