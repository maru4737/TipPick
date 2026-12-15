import unittest

from src.execution.contracts import ExecutionObservation, ExecutionRequest
from src.execution.usage import UsageValidationError, validate_completion, validate_usage


def req(provider="chat_web"):
    return ExecutionRequest(
        execution_id="exec-1", command_id="cmd-1", step_key="draft", task_kind="draft_write",
        role="content", attempt=1, input_hash="h", route_version="v1",
        profile_key="web-text-instant" if provider == "chat_web" else "development",
        instruction="draft", context={}, attachment_ids=[], schema_version="1",
        idempotency_key="k", deadline_at="2026-12-15T01:00:00+00:00",
    )


def observation(completion, usage):
    return ExecutionObservation("exec-1", "SUCCEEDED", {"text": "ok"}, [], completion, usage, None, None)


class UsageValidationTests(unittest.TestCase):
    def test_confirmed_web_without_tokens_is_valid(self):
        validate_completion(req(), observation(
            {"status": "CONFIRMED", "evidenceRef": "e:1", "outputHash": "hash"},
            {"channel": "chat_web", "status": "NOT_EXPOSED", "inputTokens": None, "outputTokens": None},
        ))

    def test_missing_completion_is_not_success(self):
        with self.assertRaises(UsageValidationError):
            validate_completion(req(), observation(None, {"channel": "chat_web", "status": "NOT_EXPOSED"}))

    def test_legacy_unknown_not_promoted(self):
        with self.assertRaises(UsageValidationError):
            validate_usage("codex_cli", {"channel": "codex_subscription", "status": "UNKNOWN", "inputTokens": None, "outputTokens": None})

    def test_null_usage_is_not_displayed_as_zero(self):
        usage = {"channel": "chat_web", "status": "NOT_EXPOSED", "inputTokens": None, "outputTokens": None}
        validate_usage("chat_web", usage)
        self.assertIsNone(usage["inputTokens"])
        self.assertIsNone(usage["outputTokens"])


if __name__ == "__main__":
    unittest.main()
