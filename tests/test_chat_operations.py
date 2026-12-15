import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from src.chat_bridge.journal import BridgeJournal
from src.chat_bridge.operations import (
    collection_can_continue,
    dispatch_allowed_after_rollback,
    schedule_identity,
)


class ChatOperationsTests(unittest.TestCase):
    def test_schedule_dedupes_kst_day(self):
        value = datetime(2026, 12, 15, 6, 0)
        self.assertEqual(schedule_identity(value), "2026-12-15")
        self.assertFalse(schedule_identity(value) not in {"2026-12-15"})

    def test_cli_outage_keeps_chat_collection(self):
        self.assertTrue(collection_can_continue({"local": "READY", "chat_web": "UNAVAILABLE", "codex_cli": "UNAVAILABLE"}))

    def test_restart_recovers_external_turn(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "journal.json"
            first = BridgeJournal(path)
            first.mark_submitting("e-1", "marker-1", "conversation-1")
            second = BridgeJournal(path)
            self.assertEqual(second.find_turn("e-1")["marker"], "marker-1")

    def test_rollback_does_not_dispatch_new_workflow(self):
        self.assertFalse(dispatch_allowed_after_rollback(True))
        self.assertTrue(dispatch_allowed_after_rollback(False))


if __name__ == "__main__":
    unittest.main()
