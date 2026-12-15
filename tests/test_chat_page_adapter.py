import unittest

from src.chat_bridge.page_adapter import ChatPageAdapter


class ChatPageAdapterTests(unittest.TestCase):
    def test_mode_unknown_is_not_ready(self):
        report = ChatPageAdapter.classify_probe({"logged_in": True, "mode": None, "model_label": "Instant"})

        self.assertEqual(report["status"], "UNAVAILABLE")
        self.assertEqual(report["reason"], "MODE_UNKNOWN")

    def test_login_expired_is_waiting_login(self):
        report = ChatPageAdapter.classify_probe({"logged_in": False, "mode": "text", "model_label": "Instant"})

        self.assertEqual(report["status"], "WAITING_LOGIN")

    def test_streaming_is_not_completion(self):
        self.assertFalse(ChatPageAdapter.is_completed({"state": "STREAMING", "send_button_enabled": True}))
        self.assertTrue(ChatPageAdapter.is_completed({"state": "COMPLETED", "send_button_enabled": True, "response_stable": True}))


if __name__ == "__main__":
    unittest.main()
