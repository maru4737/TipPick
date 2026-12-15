import sqlite3
import unittest

from src.content.workflow import build_workflow, dependents_for
from src.execution.contracts import ExecutionObservation
from src.execution.dispatcher import WorkflowDispatcher
from src.execution.migrations import migrate
from src.execution.store import ExecutionStore


class Provider:
    def __init__(self, provider, state="SUCCEEDED"):
        self.provider = provider
        self.state = state
        self.submits = 0

    def submit(self, request):
        self.submits += 1
        return request.execution_id

    def poll(self, handle):
        if self.state != "SUCCEEDED":
            return ExecutionObservation(handle, self.state, None, [], None, {"channel": self.provider, "status": "NOT_APPLICABLE"}, "PROVIDER_UNAVAILABLE")
        artifacts = [f"image-{index}" for index in range(2)] if "image_generate" in handle else []
        return ExecutionObservation(handle, "SUCCEEDED", {"text": "generated"}, artifacts, {"status": "CONFIRMED", "evidenceRef": f"{self.provider}:evidence", "outputHash": "hash"}, {"channel": self.provider, "status": "NOT_EXPOSED"})


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        migrate(self.db)
        self.store = ExecutionStore(self.db)

    def tearDown(self):
        self.db.close()

    def test_content_completes_when_cli_disabled(self):
        local = Provider("local")
        chat = Provider("chat_web")
        dispatcher = WorkflowDispatcher(self.store, {"local": local, "chat_web": chat})

        dispatcher.start({"id": "cmd-1", "kind": "content", "topic": "생활 팁", "publish": True}, [])
        for _ in range(12):
            dispatcher.tick()

        states = [row[0] for row in self.db.execute("SELECT state FROM provider_executions")]
        self.assertTrue(states)
        self.assertTrue(all(state == "SUCCEEDED" for state in states))
        self.assertEqual(chat.submits, 5)
        self.assertEqual(local.submits, 4)

    def test_source_fetch_survives_chat_outage(self):
        local = Provider("local")
        chat = Provider("chat_web", "WAITING_PROVIDER")
        dispatcher = WorkflowDispatcher(self.store, {"local": local, "chat_web": chat})
        dispatcher.start({"id": "cmd-2", "kind": "content", "topic": "세탁", "publish": False}, [])
        dispatcher.tick()
        dispatcher.tick()

        rows = list(self.db.execute("SELECT task_kind, state FROM provider_executions ORDER BY created_at"))
        self.assertEqual(rows[0]["task_kind"], "source_fetch")
        self.assertEqual(rows[0]["state"], "SUCCEEDED")
        self.assertEqual(rows[1]["state"], "WAITING_PROVIDER")

    def test_document_request_not_published(self):
        nodes = build_workflow({"id": "cmd-3", "kind": "document", "topic": "회의 문서", "publish": True}, [])
        self.assertNotIn("article_publish", [node["task_kind"] for node in nodes])

    def test_content_requires_two_independently_reviewed_images(self):
        nodes = build_workflow({"id": "cmd-images", "kind": "content", "topic": "정리", "publish": True}, [])
        image_nodes = {node["task_kind"]: node for node in nodes if node["task_kind"] in {"image_generate", "image_review"}}
        self.assertEqual(image_nodes["image_generate"]["image_minimum"], 2)
        self.assertEqual(image_nodes["image_review"]["image_minimum"], 2)
        self.assertEqual(image_nodes["image_review"]["dependencies"], ["image_generate"])
        render = next(node for node in nodes if node["task_kind"] == "render_check")
        self.assertIn("image_review", render["dependencies"])

    def test_repair_reexecutes_only_dependents(self):
        nodes = build_workflow({"id": "cmd-4", "kind": "content", "topic": "정리", "publish": True}, [])
        affected = dependents_for(nodes, "draft_write")
        self.assertEqual(affected, {"content_review", "render_check", "article_save", "article_publish"})
        self.assertNotIn("source_fetch", affected)

    def test_writer_and_reviewer_separate_chats(self):
        nodes = build_workflow({"id": "cmd-5", "kind": "content", "topic": "정리", "publish": False}, [])
        writer = next(node for node in nodes if node["task_kind"] == "draft_write")
        reviewer = next(node for node in nodes if node["task_kind"] == "content_review")
        self.assertNotEqual(writer["role"], reviewer["role"])
        self.assertNotEqual(writer["instance_key"], reviewer["instance_key"])

    def test_provider_quota_wait_not_blindly_requeued(self):
        local = Provider("local")
        chat = Provider("chat_web", "WAITING_PROVIDER")
        dispatcher = WorkflowDispatcher(self.store, {"local": local, "chat_web": chat})
        dispatcher.start({"id": "cmd-6", "kind": "content", "topic": "정리", "publish": False}, [])
        dispatcher.tick()
        dispatcher.tick()
        first_count = chat.submits
        dispatcher.tick()
        self.assertEqual(chat.submits, first_count)


if __name__ == "__main__":
    unittest.main()
