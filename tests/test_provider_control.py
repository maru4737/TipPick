import unittest

from src.control.provider_view import execution_view, summarize_provider_states
from src.control.provider_status import provider_status


class ProviderControlTests(unittest.TestCase):
    def test_missing_usage_shows_unavailable(self):
        view = execution_view({"provider": "chat_web", "role": "content", "state": "SUCCEEDED", "output": {"text": "ok"}, "usage": {"status": "NOT_EXPOSED"}})
        self.assertEqual(view["usage"]["label"], "사용량 미제공")
        self.assertNotIn("inputTokens", view["usage"])

    def test_flow_click_opens_stage_contract(self):
        view = execution_view({"provider": "chat_web", "role": "content", "stage": "draft_write", "state": "RUNNING", "output": {"text": "writing"}, "usage": {"status": "NOT_EXPOSED"}})
        self.assertEqual(view["stage"], "draft_write")
        self.assertEqual(view["summary"], "writing")

    def test_provider_outage_not_global_failure(self):
        result = summarize_provider_states([
            {"provider": "local", "status": "READY"},
            {"provider": "chat_web", "status": "UNAVAILABLE"},
        ])
        self.assertEqual(result["status"], "PARTIAL_OUTAGE")
        self.assertTrue(result["localAvailable"])

    def test_internal_bridge_route_not_public(self):
        public = str(provider_status())
        self.assertNotIn("ABF_CHAT_BRIDGE_URL", public)
        self.assertNotIn("127.0.0.1:9876", public)


if __name__ == "__main__":
    unittest.main()
