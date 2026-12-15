import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from src.execution.contracts import ExecutionObservation, ExecutionRequest
from src.execution.migrations import migrate
from src.execution.store import ExecutionStore
from src.control.store import ControlStore


def request(execution_id="exec-1"):
    return ExecutionRequest(
        execution_id=execution_id,
        command_id="cmd-1",
        step_key="draft",
        task_kind="draft_write",
        role="content",
        attempt=1,
        input_hash="input-hash",
        route_version="chat-v1",
        profile_key="web-text-instant",
        instruction="write a draft",
        context={"topic": "laundry"},
        attachment_ids=[],
        schema_version="1",
        idempotency_key="cmd-1:draft:input-hash:1",
        deadline_at="2026-12-15T01:00:00+00:00",
    )


class ExecutionStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        migrate(self.db)
        self.store = ExecutionStore(self.db)
        self.now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.db.close()

    def test_reserve_is_idempotent(self):
        first = self.store.reserve(request())
        second = self.store.reserve(request("different-id"))

        self.assertEqual(first.execution_id, second.execution_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM provider_executions").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM execution_outbox").fetchone()[0], 1)

    def test_stale_epoch_rejected(self):
        self.store.reserve(request())
        claimed = self.store.claim("worker-a", self.now, 30)
        self.assertIsNotNone(claimed)
        self.assertTrue(self.store.renew(claimed["execution_id"], claimed["lease_epoch"], self.now + timedelta(seconds=20)))
        current = self.store.claim("worker-b", self.now + timedelta(seconds=51), 30)
        self.assertIsNotNone(current)

        stale = ExecutionObservation(
            execution_id=claimed["execution_id"],
            state="SUCCEEDED",
            output={"text": "stale"},
            artifact_ids=[],
            completion={"status": "CONFIRMED"},
            usage={"channel": "chat_web", "status": "NOT_EXPOSED"},
            failure_code=None,
            next_attempt_at=None,
        )
        self.assertFalse(self.store.apply_observation(stale, claimed["lease_epoch"]))
        row = self.db.execute("SELECT state, output_json FROM provider_executions").fetchone()
        self.assertEqual(row["state"], "RUNNING")
        self.assertIsNone(row["output_json"])

    def test_migration_twice_preserves_legacy(self):
        legacy = sqlite3.connect(":memory:")
        legacy.execute("CREATE TABLE legacy_articles (id TEXT PRIMARY KEY, title TEXT)")
        legacy.execute("INSERT INTO legacy_articles VALUES ('article-1', 'keep')")
        migrate(legacy)
        migrate(legacy)

        self.assertEqual(legacy.execute("SELECT title FROM legacy_articles WHERE id='article-1'").fetchone()[0], "keep")
        self.assertEqual(legacy.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 1)
        legacy.close()

    def test_request_saved_before_dispatch(self):
        handle = self.store.reserve(request())
        row = self.db.execute("SELECT state FROM provider_executions WHERE id=?", (handle.execution_id,)).fetchone()

        self.assertEqual(row["state"], "PENDING")
        self.assertEqual(self.db.execute("SELECT state FROM execution_outbox WHERE execution_id=?", (handle.execution_id,)).fetchone()[0], "PENDING")

    def test_control_store_applies_execution_migration(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite3") as handle:
            store = ControlStore(handle.name)
            self.assertIsNotNone(store.db.execute("SELECT 1 FROM sqlite_master WHERE name='provider_executions'").fetchone())
            store.close()


if __name__ == "__main__":
    unittest.main()
