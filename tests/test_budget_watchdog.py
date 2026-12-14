from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.control.store import ControlStore, ValidationError
from src.control.watchdog import check_once
from src.control.runner import CodexRunner, RunnerBlocked, RunnerConfig, route_for_team, semantic_status, validate_model


class BudgetWatchdogTests(unittest.TestCase):
    def test_runner_is_fail_closed_and_routes_only_allowed_models(self) -> None:
        config = RunnerConfig(False, "/missing/codex", Path.cwd(), 30, False, "codex_subscription")
        runner = CodexRunner(config)
        info = runner.status()
        self.assertFalse(info["ready"])
        self.assertEqual(info["status"], "DISABLED")
        self.assertEqual(route_for_team("development"), ("gpt-5.6-terra", "medium"))
        with self.assertRaises(RunnerBlocked):
            validate_model("gpt-6-astra")
        with self.assertRaises(RunnerBlocked):
            runner.invoke({"target_team": "development", "text": "x"}, {"taskId": "t"})
        self.assertEqual(semantic_status("SUCCEEDED", "bwrap: Operation not permitted"), "BLOCKED")
        self.assertEqual(semantic_status("SUCCEEDED", "tests passed; changed files: none"), "SUCCEEDED")

    def test_astra_and_unknown_models_are_denied(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td) / "db.sqlite3")
            with self.assertRaises(ValidationError):
                store.validate_model("gpt-6-astra")
            with self.assertRaises(ValidationError):
                store.validate_model("unknown")
            store.validate_model("gpt-5.6-terra")
            store.close()

    def test_unknown_receipt_is_held(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "db.sqlite3"
            store = ControlStore(path)
            reservation = store.reserve_budget("r1", "codex_subscription", "task-1", 0)
            self.assertEqual(reservation["status"], "HELD")
            settled = store.reconcile_budget("r1", "UNKNOWN", None)
            self.assertEqual(settled["status"], "HELD")
            with self.assertRaises(ValidationError):
                store.reserve_budget("r2", "approved_api", "task-2", 0.1)
            store.close()

    def test_watchdog_writes_local_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "db.sqlite3"
            out = Path(td) / "watchdog.json"
            store = ControlStore(db)
            store.heartbeat("control.web", "READY", "test")
            store.close()
            result = check_once(db, out)
            self.assertEqual(result["status"], "HEALTHY")
            self.assertEqual(json.loads(out.read_text())["externalMonitor"], "NOT_CONNECTED")


if __name__ == "__main__":
    unittest.main()
