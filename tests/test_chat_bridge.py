import tempfile
import unittest
from pathlib import Path

from src.chat_bridge.journal import BridgeJournal
from src.chat_bridge.service import BridgeService, BridgeServiceError
from src.execution.contracts import ExecutionRequest
from src.execution.providers.chat_web import ChatWebProvider


def request(execution_id="e-1"):
    return ExecutionRequest(execution_id, "cmd-1", "draft", "draft_write", "content", 1, "hash", "chat-v1", "web-text-instant", "draft", {}, [], "1", "marker", None)


class FakeAdapter:
    def __init__(self, probe=None, turn=None):
        self.probe_state = probe or {"status": "READY"}
        self.turn = turn or {"state": "COMPLETED", "response_stable": True, "text": "done", "message_ref": "m-1"}
        self.submits = 0

    def probe(self):
        return self.probe_state

    def submit(self, conversation_id, prompt, attachment_ids, request_marker):
        self.submits += 1
        return {"status": "SENT", "conversation_id": conversation_id, "message_ref": "m-1"}

    def observe(self, conversation_id, request_marker):
        return dict(self.turn, conversation_id=conversation_id, request_marker=request_marker)


class ChatBridgeTests(unittest.TestCase):
    def test_crash_after_send_observes_existing_turn(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = BridgeJournal(Path(directory) / "journal.json")
            adapter = FakeAdapter()
            first = BridgeService(adapter, journal)
            with self.assertRaises(RuntimeError):
                first.process(request(), crash_after_submit=True)
            second = BridgeService(adapter, journal)

            result = second.process(request())

            self.assertEqual(result.state, "SUCCEEDED")
            self.assertEqual(adapter.submits, 1)

    def test_login_expiry_keeps_job(self):
        with tempfile.TemporaryDirectory() as directory:
            service = BridgeService(FakeAdapter({"status": "WAITING_LOGIN"}), BridgeJournal(Path(directory) / "j.json"))
            result = service.process(request())
            self.assertEqual(result.state, "WAITING_LOGIN")

    def test_dom_change_not_fake_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = FakeAdapter(turn={"state": "STREAMING", "response_stable": False})
            result = BridgeService(adapter, BridgeJournal(Path(directory) / "j.json")).process(request())
            self.assertEqual(result.state, "WAITING_PROVIDER")

    def test_late_callback_after_cancel_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = BridgeJournal(Path(directory) / "j.json")
            journal.cancel("e-1")
            result = BridgeService(FakeAdapter(), journal).process(request())
            self.assertEqual(result.state, "CANCELLED")

    def test_concurrent_profile_owner_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = BridgeJournal(Path(directory) / "j.json")
            journal.acquire_profile("owner-a")
            with self.assertRaises(BridgeServiceError):
                journal.acquire_profile("owner-b")

    def test_provider_reads_bridge_capability_without_exposing_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            bridge = BridgeService(FakeAdapter(), BridgeJournal(Path(directory) / "j.json"))
            capability = ChatWebProvider(bridge).capabilities()
            self.assertEqual(capability.status, "UNAVAILABLE")
            self.assertEqual(capability.model_identity_status, "UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
