from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from pathlib import Path

from src.control.server import WEB_HTML, classify_intent, compose_health, serve
from src.control.store import ConflictError, ControlStore, ValidationError


class StoreTests(unittest.TestCase):
    def test_intent_classifier_does_not_treat_action_as_read_only(self) -> None:
        self.assertEqual(classify_intent("현재 상태를 보여줘"), "read_only")
        self.assertEqual(classify_intent("T-031 구현을 진행해줘"), "development")
        self.assertEqual(classify_intent("콘텐츠 추가 프로세스를 실행해"), "content_run")
        self.assertEqual(classify_intent("내년에 결혼하면 100만원 준다는 내용으로 글을 만들어줘"), "content_run")

    def test_owner_command_defaults_to_pm(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td) / "control.sqlite3")
            command = store.create_command("owner", {"clientRequestId": "pm-default", "text": "콘텐츠를 만들어줘"})
            self.assertEqual(command["target_team"], "pm")
            event = store.get_events(command["id"])[0]
            self.assertEqual(event["payload"]["routing"], "owner-default-pm")
            store.close()

    def test_command_idempotency_and_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td) / "control.sqlite3")
            payload = {"clientRequestId": "same", "targetTeam": "development", "text": "검색 기능을 먼저 구현해"}
            first = store.create_command("owner", payload)
            again = store.create_command("owner", payload)
            self.assertEqual(first["id"], again["id"])
            with self.assertRaises(ConflictError):
                store.create_command("owner", {**payload, "text": "다른 지시"})
            with self.assertRaises(ValidationError):
                store.create_command("owner", {"clientRequestId": "x", "targetTeam": "root", "text": "bad"})
            store.close()

    def test_pause_and_restart_persist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "control.sqlite3"
            store = ControlStore(path)
            store.set_pause("content-publication", True, "owner")
            cmd = store.create_command("owner", {"clientRequestId": "x", "targetTeam": "pm", "text": "상태 확인"})
            store.close()
            restarted = ControlStore(path)
            self.assertTrue(restarted.is_paused("content-publication"))
            self.assertEqual(restarted.get_command(cmd["id"])["text"], "상태 확인")
            restarted.close()

    def test_message_dedupe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td) / "control.sqlite3")
            msg = {"runId": "r", "discussionId": "d", "taskId": "t", "sender": "pm", "recipient": "development", "type": "REQUEST", "body": "작업", "idempotencyKey": "k"}
            a = store.add_message(msg)
            b = store.add_message(msg)
            self.assertEqual(a["message_id"], b["message_id"])
            store.close()

    def test_task_fencing_rejects_stale_worker_and_memory_is_versioned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td) / "control.sqlite3")
            command = store.create_command("owner", {"clientRequestId": "lease", "targetTeam": "development", "text": "작업"})
            task = store.add_task(command["id"], "작업", "development")
            first = store.acquire_task_lease(task["taskId"], "worker-a")
            second = store.acquire_task_lease(task["taskId"], "worker-a", ttl_seconds=901)
            self.assertGreater(second["epoch"], first["epoch"])
            with self.assertRaises(ConflictError):
                store.update_task(task["taskId"], "SUCCEEDED", "gpt-5.6-terra", {"ok": True}, first)
            store.update_task(task["taskId"], "RUNNING", "gpt-5.6-terra", {"ok": True}, second)
            memory = store.save_memory("blog-default", "development", "결정", "현재 계약", ["ADR-001"])
            self.assertEqual(store.list_memory()[0]["memoryId"], memory["memoryId"])
            report = store.daily_report("2026-12-10")
            self.assertEqual(report["date"], "2026-12-10")
            store.close()


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()
        self.db = Path(self.td.name) / "control.sqlite3"
        self.server = serve(self.db, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.service.close()
        self.server.server_close()
        self.td.cleanup()

    def request(self, path: str, method: str = "GET", payload: dict | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=3) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_auth_and_command_flow(self) -> None:
        status, body = self.request("/control/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["runner"], "MOCK_ONLY / WAITING_FOR_RUNNER")
        status, runner = self.request("/control/runner")
        self.assertEqual(status, 200)
        self.assertFalse(runner["ready"])
        self.assertEqual(runner["status"], "DISABLED")
        status, orchestration = self.request("/control/orchestration")
        self.assertEqual(status, 200)
        self.assertFalse(orchestration["ready"])
        self.assertNotIn("astra", [model.lower() for model in orchestration["allowedModels"]])
        self.assertEqual({item["reasoning"] for item in orchestration["modelPolicy"]}, {"medium", "low"})
        self.assertEqual({item["model"] for item in orchestration["modelPolicy"]}, {"gpt-5.6-terra", "gpt-5.6-luna"})
        self.assertIn("image-qa", [team["id"] for team in orchestration["teams"]])
        status, body = self.request("/control/commands", "POST", {"clientRequestId": "api-1", "targetTeam": "development", "text": "검색 기능을 먼저 구현해"})
        self.assertEqual(status, 202)
        command_id = body["command"]["id"]
        deadline = time.monotonic() + 5
        while True:
            status, command = self.request(f"/control/commands/{command_id}")
            if command['command']['state'] == 'WAITING_FOR_RUNNER' or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        self.assertEqual(status, 200)
        self.assertEqual(command["command"]["state"], "WAITING_FOR_RUNNER")
        status, messages = self.request("/control/messages")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(messages["messages"]), 2)
        status, reports = self.request("/control/reports")
        self.assertEqual(status, 200)
        self.assertEqual(reports["status"], "LOCAL_READY")

    def test_policy_command_waits_for_approval(self) -> None:
        status, body = self.request("/control/commands", "POST", {"clientRequestId": "api-2", "targetTeam": "content", "text": "내일부터 하루 2개 발행"})
        self.assertEqual(status, 202)
        time.sleep(1)
        status, command = self.request(f"/control/commands/{body['command']['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(command["command"]["state"], "WAITING_APPROVAL")

    def test_content_request_goes_to_pm_pipeline_without_draft_approval(self) -> None:
        service=self.server.service
        service._stop.set()
        service._runner.join(timeout=2)
        command=service.store.create_command('owner', {'clientRequestId':'pm-content','text':'콘텐츠 초안 제작'})
        service._process(command)
        self.assertEqual(service.store.get_command(command['id'])['state'],'WAITING_FOR_RUNNER')
        with patch.object(service.runner,'status',return_value={'ready':True}), patch.object(service.content,'run') as run:
            service._process(service.store.get_command(command['id']))
            run.assert_called_once()
        self.assertNotEqual(service.store.get_command(command['id'])['state'],'WAITING_APPROVAL')

    def test_second_service_cannot_process_same_queue(self) -> None:
        from src.control.server import ControlService
        with self.assertRaises(RuntimeError):
            ControlService(self.db)

    def test_control_page_has_mobile_layout(self) -> None:
        self.assertIn('name="viewport"', WEB_HTML)
        self.assertIn('overflow-x:auto', WEB_HTML)
        self.assertIn('@media(max-width:640px)', WEB_HTML)
        self.assertIn('.row>*', WEB_HTML)
        self.assertNotIn('CONTROL_AUTH_TOKEN', WEB_HTML)
        self.assertNotIn('localStorage', WEB_HTML)
        self.assertIn('id="quick-command"', WEB_HTML)
        self.assertIn('업무 지시 접수', WEB_HTML)
        self.assertIn('execution-notice', WEB_HTML)
        self.assertIn('승인 대기', WEB_HTML)

    def test_health_uses_live_runner_state(self) -> None:
        base = {"runner": "MOCK_ONLY", "modelCalls": "DISABLED_UNTIL_POLICY_APPROVAL"}
        live = compose_health(base, {"ready": True, "status": "READY", "reason": "allowlisted"})
        self.assertEqual(live["runner"], "CODEX_CLI / READY")
        self.assertTrue(live["runnerReady"])
        self.assertEqual(live["modelCalls"], "READY_ALLOWLISTED_ONLY")
        waiting = compose_health(base, {"ready": False, "status": "DISABLED", "reason": "not enabled"})
        self.assertEqual(waiting["modelCalls"], "DISABLED_UNTIL_RUNNER_READY")

    def test_control_page_has_live_activity_pipeline(self) -> None:
        self.assertIn('id="runtime-live"', WEB_HTML)
        self.assertIn('id="activity-panel"', WEB_HTML)
        self.assertIn('.pipeline-step.active', WEB_HTML)
        self.assertIn('s.runnerReady||r.ready||r.status===\'READY\'', WEB_HTML)
        self.assertIn('setInterval(load,5000)', WEB_HTML)

    def test_owner_dashboard_uses_readable_results_instead_of_json_dumps(self) -> None:
        self.assertIn('id="blog-link"', WEB_HTML)
        self.assertIn('블로그로 이동', WEB_HTML)
        for label in ('내가 지시한 일', '처리한 내용', '자동 처리 상태', '확인된 차단 이유', '처리 기록 보기', '내 지시 원문 보기'):
            self.assertIn(label, WEB_HTML)
        self.assertNotIn('<pre', WEB_HTML)
        self.assertNotIn('<!--APP_SCRIPT-->', WEB_HTML)


if __name__ == "__main__":
    unittest.main()
