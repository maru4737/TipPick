import unittest

from src.execution.router import resolve_route


ROUTING = {
    "version": "chat-v1",
    "routes": {
        "draft_write": {"provider": "chat_web", "profile_key": "web-text-instant"},
        "code_change": {"provider": "codex_cli", "profile_key": "development"},
        "source_fetch": {"provider": "local", "profile_key": "collector"},
    },
}


class ExecutionRoutingTests(unittest.TestCase):
    def test_text_routes_to_chat(self):
        self.assertEqual(resolve_route("draft_write", ROUTING), {
            "provider": "chat_web", "profile_key": "web-text-instant", "route_version": "chat-v1"
        })

    def test_code_routes_to_cli(self):
        self.assertEqual(resolve_route("code_change", ROUTING)["provider"], "codex_cli")

    def test_crawl_routes_local(self):
        self.assertEqual(resolve_route("source_fetch", ROUTING)["provider"], "local")

    def test_unknown_route_no_fallback(self):
        with self.assertRaises(KeyError):
            resolve_route("unknown", ROUTING)


if __name__ == "__main__":
    unittest.main()
