from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.execution.migrations import migrate as migrate_execution_schema


TEAMS = (
    "pm",
    "architecture",
    "development",
    "qa-security",
    "infrastructure",
    "research",
    "content",
    "design",
    "image-qa",
    "publishing-analytics",
)
TEAM_LABELS = {
    "pm": "PM/아키텍처",
    "architecture": "설계",
    "development": "개발",
    "qa-security": "QA/보안",
    "infrastructure": "인프라",
    "research": "리서치",
    "content": "콘텐츠",
    "design": "디자인 스튜디오",
    "image-qa": "이미지 QA",
    "publishing-analytics": "발행/성과",
}

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS owner_commands (
  id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  client_request_id TEXT NOT NULL,
  target_team TEXT NOT NULL,
  text TEXT NOT NULL,
  priority TEXT NOT NULL DEFAULT 'normal',
  state TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  policy_version INTEGER NOT NULL DEFAULT 1,
  parent_command_id TEXT,
  result_json TEXT,
  UNIQUE(actor_id, client_request_id)
);
CREATE TABLE IF NOT EXISTS command_plans (
  id TEXT PRIMARY KEY,
  command_id TEXT NOT NULL REFERENCES owner_commands(id),
  version INTEGER NOT NULL,
  plan_json TEXT NOT NULL,
  plan_hash TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(command_id, version)
);
CREATE TABLE IF NOT EXISTS command_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  command_id TEXT NOT NULL REFERENCES owner_commands(id),
  type TEXT NOT NULL,
  sanitized_payload TEXT NOT NULL,
  utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS teams (
  id TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  model_role TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'IDLE'
);
CREATE TABLE IF NOT EXISTS team_messages (
  message_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  discussion_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  sender TEXT NOT NULL,
  recipient TEXT NOT NULL,
  type TEXT NOT NULL,
  body TEXT NOT NULL,
  evidence_refs TEXT NOT NULL,
  in_reply_to TEXT,
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  usage_id TEXT
);
CREATE TABLE IF NOT EXISTS discussion_state (
  discussion_id TEXT PRIMARY KEY,
  rounds INTEGER NOT NULL DEFAULT 0,
  message_count INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
  task_id TEXT PRIMARY KEY,
  command_id TEXT NOT NULL REFERENCES owner_commands(id),
  run_id TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  model TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 0,
  evidence_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_leases (
  task_id TEXT PRIMARY KEY REFERENCES tasks(task_id),
  epoch INTEGER NOT NULL,
  token TEXT NOT NULL UNIQUE,
  owner TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS team_memory (
  memory_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  team_id TEXT NOT NULL,
  task_id TEXT,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  source_refs TEXT NOT NULL,
  version INTEGER NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_team_memory_scope ON team_memory(project_id, team_id, status, updated_at);
CREATE TABLE IF NOT EXISTS usage_ledger (
  id TEXT PRIMARY KEY,
  ledger TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT,
  status TEXT NOT NULL,
  input_tokens INTEGER,
  output_tokens INTEGER,
  estimated_usd REAL,
  actual_usd REAL,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS budget_reservations (
  id TEXT PRIMARY KEY,
  ledger TEXT NOT NULL,
  scope TEXT NOT NULL,
  max_usd REAL NOT NULL,
  status TEXT NOT NULL,
  settled_usd REAL,
  receipt_status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS control_flags (
  scope TEXT PRIMARY KEY,
  paused INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  actor_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  result TEXT NOT NULL,
  sanitized_details TEXT NOT NULL,
  occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS heartbeats (
  component TEXT PRIMARY KEY,
  last_seen TEXT NOT NULL,
  status TEXT NOT NULL,
  detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policy_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  version INTEGER NOT NULL,
  status TEXT NOT NULL,
  timezone TEXT NOT NULL,
  json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_reports (
  report_date TEXT PRIMARY KEY,
  report_json TEXT NOT NULL,
  generated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_collection_runs (
  id TEXT PRIMARY KEY,
  local_date TEXT NOT NULL UNIQUE,
  scheduled_for TEXT NOT NULL,
  trigger TEXT NOT NULL,
  status TEXT NOT NULL,
  model TEXT NOT NULL,
  reasoning TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 1,
  item_count INTEGER NOT NULL DEFAULT 0,
  brief_json TEXT,
  receipt_json TEXT,
  error TEXT,
  detail_json TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_collection_items (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES source_collection_runs(id),
  source_kind TEXT NOT NULL,
  rank INTEGER NOT NULL,
  popularity_signal TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT NOT NULL,
  snippet TEXT NOT NULL,
  domain TEXT NOT NULL,
  published_at TEXT,
  query TEXT NOT NULL,
  rights_status TEXT NOT NULL,
  use_policy TEXT NOT NULL,
  checked_at TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(run_id, url)
);
CREATE INDEX IF NOT EXISTS idx_collection_items_topic ON source_collection_items(title, snippet, checked_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StoreError(Exception):
    pass


class ValidationError(StoreError):
    pass


class ConflictError(StoreError):
    pass


class ControlStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()
        migrate_execution_schema(self.db)
        self._seed()

    def close(self) -> None:
        with self._lock:
            self.db.close()

    def _seed(self) -> None:
        with self._lock, self.db:
            for team in TEAMS:
                self.db.execute(
                    "INSERT INTO teams(id,label,model_role) VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET model_role=excluded.model_role",
                    (team, TEAM_LABELS[team], self._team_model_role(team)),
                )
            if self.db.execute("SELECT 1 FROM policy_state WHERE id=1").fetchone() is None:
                policy = {
                    "projectId": "blog-default",
                    "status": "PROPOSED_NOT_APPROVED",
                    "autoPublishEnabled": False,
                    "imageGenerationEnabled": False,
                    "runner": "MOCK_ONLY",
                    "allowedModels": ["gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"],
                    "deniedModels": ["astra"],
                    "dailyPublishLimit": 3,
                    "timezone": "Asia/Seoul",
                    "sourceCollection": {
                        "enabled": True,
                        "scheduleLocalTime": "06:00",
                        "timezone": "Asia/Seoul",
                        "channels": ["news", "blog", "community"],
                        "maxItemsPerChannel": 5,
                        "model": "gpt-5.6-sol",
                        "reasoning": "high",
                    },
                }
                self.db.execute(
                    "INSERT INTO policy_state(id,version,status,timezone,json,updated_at) VALUES(1,?,?,?,?,?)",
                    (1, policy["status"], policy["timezone"], json.dumps(policy, ensure_ascii=False), utc_now()),
                )

    @staticmethod
    def _team_model_role(team: str) -> str:
        from .runner import route_for_team
        model, effort = route_for_team(team)
        return f"{model} / {effort} (configured; actual usage recorded per task)"

    def _audit(self, actor: str, action: str, result: str, details: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO audit_events VALUES (?,?,?,?,?,?)",
            (str(uuid.uuid4()), actor, action, result, json.dumps(details, ensure_ascii=False), utc_now()),
        )

    def _event(self, command_id: str, event_type: str, payload: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO command_events(command_id,type,sanitized_payload,utc) VALUES(?,?,?,?)",
            (command_id, event_type, json.dumps(payload, ensure_ascii=False), utc_now()),
        )

    def create_command(self, actor_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        client_id = payload.get("clientRequestId")
        requested_team = payload.get("targetTeam")
        # The owner addresses the PM by default. Direct team routing remains
        # available when explicitly selected in Control.Web or the API.
        team = "pm" if requested_team in (None, "", "auto") else requested_team
        text = payload.get("text")
        if not isinstance(client_id, str) or not client_id or len(client_id) > 128:
            raise ValidationError("clientRequestId is required and must be <=128 characters")
        if team not in TEAMS:
            raise ValidationError("targetTeam is not allowlisted")
        if not isinstance(text, str) or not text.strip() or len(text) > 8000:
            raise ValidationError("text is required and must be <=8000 characters")
        priority = payload.get("priorityHint", "normal")
        request_kind = payload.get('requestKind', 'auto')
        stage = payload.get('stage', '')
        parent_id = payload.get('parentCommandId')
        if request_kind not in ('auto', 'development', 'content_run', 'read_only'):
            raise ValidationError('invalid request kind')
        if not isinstance(stage, str) or len(stage) > 80:
            raise ValidationError('invalid stage')
        if parent_id is not None and (not isinstance(parent_id, str) or not self.get_command(parent_id)):
            raise ValidationError('parent command not found')
        if priority not in {"low", "normal", "high"}:
            raise ValidationError("priorityHint is invalid")
        now = utc_now()
        with self._lock, self.db:
            existing = self.db.execute(
                "SELECT * FROM owner_commands WHERE actor_id=? AND client_request_id=?",
                (actor_id, client_id),
            ).fetchone()
            if existing:
                original = self.get_events(existing['id'])[0]['payload']
                if (existing["text"] != text or existing["target_team"] != team
                    or existing['parent_command_id'] != parent_id
                    or original.get('requestKind', 'auto') != request_kind
                    or original.get('stage', '') != stage):
                    raise ConflictError("idempotency key was reused with different command data")
                return dict(existing)
            command_id = "cmd_" + uuid.uuid4().hex[:20]
            correlation_id = "cor_" + uuid.uuid4().hex[:20]
            self.db.execute(
                "INSERT INTO owner_commands VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    command_id,
                    actor_id,
                    client_id,
                    team,
                    text,
                    priority,
                    "RECEIVED",
                    now,
                    now,
                    correlation_id,
                    1,
                    payload.get("parentCommandId"),
                    None,
                ),
            )
            self._event(command_id, "COMMAND_RECEIVED", {
                "targetTeam": team,
                "requestedTargetTeam": requested_team or "pm",
                "routing": "owner-default-pm" if requested_team in (None, "", "auto") else "owner-selected-team",
                "priority": priority,
                "requestKind": request_kind,
                "stage": stage,
                "parentCommandId": parent_id,
            })
            self._audit(actor_id, "command.submit", "accepted", {"commandId": command_id, "targetTeam": team})
            return dict(self.db.execute("SELECT * FROM owner_commands WHERE id=?", (command_id,)).fetchone())

    def update_state(self, command_id: str, state: str, result: dict[str, Any] | None = None) -> None:
        with self._lock, self.db:
            if self.db.execute("SELECT 1 FROM owner_commands WHERE id=?", (command_id,)).fetchone() is None:
                raise ValidationError("command not found")
            if result is None:
                current = self.db.execute("SELECT result_json FROM owner_commands WHERE id=?", (command_id,)).fetchone()
                existing = json.loads(current["result_json"]) if current and current["result_json"] else {}
                if existing.get("manualQuotaOverride"):
                    result = existing
            now = utc_now()
            self.db.execute(
                "UPDATE owner_commands SET state=?,updated_at=?,result_json=? WHERE id=?",
                (state, now, json.dumps(result, ensure_ascii=False) if result else None, command_id),
            )
            self._event(command_id, "STATE_CHANGED", {"state": state, "result": result or {}})

    def get_command(self, command_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM owner_commands WHERE id=?", (command_id,)).fetchone()
            if not row:
                return None
            value = dict(row)
            value["result"] = json.loads(value.pop("result_json")) if value.get("result_json") else None
            value["plan"] = self.get_plan(command_id)
            return value

    def received_commands(self, limit: int = 20) -> list[dict[str, Any]]:
        """Read the work queue independently of the recent activity feed."""
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM owner_commands WHERE state='RECEIVED' ORDER BY created_at, id LIMIT ?",
                (min(max(limit, 1), 100),),
            ).fetchall()
            return [self._command_row(row) for row in rows]

    def list_commands(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM owner_commands ORDER BY created_at DESC LIMIT ?", (min(max(limit, 1), 100),)
            ).fetchall()
            return [self._command_row(row) for row in rows]

    def _command_row(self, row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        value["result"] = json.loads(value.pop("result_json")) if value.get("result_json") else None
        value['plan'] = self.get_plan(value['id'])
        return value

    def get_events(self, command_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute(
                "SELECT seq,type,sanitized_payload,utc FROM command_events WHERE command_id=? ORDER BY seq",
                (command_id,),
            ).fetchall()
            return [
                {"seq": row["seq"], "type": row["type"], "payload": json.loads(row["sanitized_payload"]), "utc": row["utc"]}
                for row in rows
            ]

    def create_plan(self, command: dict[str, Any], intent: str, approval_required: bool) -> dict[str, Any]:
        plan = {
            "commandId": command["id"],
            "intent": intent,
            "goal": command["text"],
            "targetTeam": command["target_team"],
            "scope": {"projectId": "blog-default", 'parentCommandId':command.get('parent_command_id'), 'stage':command.get('context',{}).get('stage'), 'replayParent':False},
            "acceptanceCriteria": ["실제 실행 증적이 있을 때만 완료"],
            "dependencies": [],
            "risk": "low" if intent == "read_only" else "medium",
            "policyVersion": command["policy_version"],
            "costEstimate": {"status": "not_estimated", "ledger": "codex_subscription", "usd": None},
            "approvalRequirements": ["owner" if approval_required else "none"],
        }
        canonical = json.dumps(plan, ensure_ascii=False, sort_keys=True).encode()
        plan_hash = hashlib.sha256(canonical).hexdigest()
        with self._lock, self.db:
            version = self.db.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM command_plans WHERE command_id=?", (command["id"],)
            ).fetchone()[0]
            self.db.execute(
                "INSERT INTO command_plans VALUES(?,?,?,?,?,?,?)",
                ("plan_" + uuid.uuid4().hex[:20], command["id"], version, json.dumps(plan, ensure_ascii=False), plan_hash, "PROPOSED", utc_now()),
            )
            self._event(command["id"], "PLAN_CREATED", {"planHash": plan_hash, "intent": intent, "approvalRequired": approval_required})
        plan["planHash"] = plan_hash
        plan["version"] = version
        return plan

    def get_plan(self, command_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute(
                "SELECT * FROM command_plans WHERE command_id=? ORDER BY version DESC LIMIT 1", (command_id,)
            ).fetchone()
            if not row:
                return None
            value = json.loads(row["plan_json"])
            value.update({"version": row["version"], "planHash": row["plan_hash"], "status": row["status"]})
            return value

    def add_message(self, message: dict[str, Any]) -> dict[str, Any]:
        required = ("runId", "discussionId", "taskId", "sender", "recipient", "type", "body", "idempotencyKey")
        if any(not isinstance(message.get(key), str) or not message[key] for key in required):
            raise ValidationError("team message required fields are missing")
        if message["recipient"] not in TEAMS and message["recipient"] != "owner":
            raise ValidationError("message recipient is not allowlisted")
        if len(message["body"]) > 4000:
            raise ValidationError("message body exceeds 4000 characters")
        created = message.get("createdAt") or utc_now()
        message_id = message.get("messageId") or "msg_" + uuid.uuid4().hex[:20]
        with self._lock, self.db:
            existing = self.db.execute(
                "SELECT * FROM team_messages WHERE idempotency_key=?", (message["idempotencyKey"],)
            ).fetchone()
            if existing:
                return dict(existing)
            discussion = self.db.execute(
                "SELECT message_count FROM discussion_state WHERE discussion_id=?", (message["discussionId"],)
            ).fetchone()
            if discussion and discussion["message_count"] >= 8:
                raise ValidationError("discussion message cap reached")
            self.db.execute(
                "INSERT INTO team_messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    message_id, message["runId"], message["discussionId"], message["taskId"], message["sender"],
                    message["recipient"], message["type"], message["body"], json.dumps(message.get("evidenceRefs", [])),
                    message.get("inReplyTo"), message["idempotencyKey"], created, message.get("usageId"),
                ),
            )
            self.db.execute(
                "INSERT INTO discussion_state(discussion_id,rounds,message_count,updated_at) VALUES(?,?,?,?) ON CONFLICT(discussion_id) DO UPDATE SET message_count=message_count+1,updated_at=excluded.updated_at",
                (message["discussionId"], 0, 1, created),
            )
            return dict(self.db.execute("SELECT * FROM team_messages WHERE message_id=?", (message_id,)).fetchone())

    def discussion_state(self, discussion_id: str) -> dict[str, Any]:
        with self._lock:
            row = self.db.execute("SELECT * FROM discussion_state WHERE discussion_id=?", (discussion_id,)).fetchone()
            return dict(row) if row else {"discussion_id": discussion_id, "rounds": 0, "message_count": 0}

    def list_messages(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM team_messages ORDER BY created_at DESC LIMIT ?", (min(max(limit, 1), 200),)).fetchall()
            result = []
            for row in rows:
                value = dict(row)
                value["evidenceRefs"] = json.loads(value.pop("evidence_refs"))
                value["inReplyTo"] = value.pop("in_reply_to")
                value["usageId"] = value.pop("usage_id")
                result.append(value)
            return result

    def add_task(self, command_id: str, title: str, team: str) -> dict[str, Any]:
        task_id = "task_" + uuid.uuid4().hex[:20]
        run_id = "run_" + uuid.uuid4().hex[:20]
        now = utc_now()
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?)",
                (task_id, command_id, run_id, title, "WAITING_FOR_RUNNER", "MOCK_ONLY", 0, json.dumps({"kind": "not_run"}), now, now),
            )
            self._event(command_id, "TASK_CREATED", {"taskId": task_id, "runId": run_id, "status": "WAITING_FOR_RUNNER", "team": team})
        return {"taskId": task_id, "runId": run_id, "status": "WAITING_FOR_RUNNER", "model": "MOCK_ONLY"}

    def update_task(self, task_id: str, status: str, model: str, evidence: dict[str, Any], lease: dict[str, Any] | None = None) -> None:
        if status not in {"WAITING_FOR_RUNNER", "RUNNING", "VERIFYING", "SUCCEEDED", "FAILED", "BLOCKED", "TIMEOUT"}:
            raise ValidationError("task status is invalid")
        if lease is not None:
            self.validate_task_lease(task_id, str(lease.get("token", "")), int(lease.get("epoch", 0)))
        with self._lock, self.db:
            if self.db.execute("SELECT 1 FROM tasks WHERE task_id=?", (task_id,)).fetchone() is None:
                raise ValidationError("task not found")
            self.db.execute(
                "UPDATE tasks SET status=?,model=?,attempt=attempt+1,evidence_json=?,updated_at=? WHERE task_id=?",
                (status, model, json.dumps(evidence, ensure_ascii=False), utc_now(), task_id),
            )

    def acquire_task_lease(self, task_id: str, owner: str, ttl_seconds: int = 900) -> dict[str, Any]:
        if not owner or len(owner) > 128:
            raise ValidationError("lease owner is required")
        if ttl_seconds < 30 or ttl_seconds > 7200:
            raise ValidationError("lease ttl must be between 30 and 7200 seconds")
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=ttl_seconds)
        with self._lock, self.db:
            if self.db.execute("SELECT 1 FROM tasks WHERE task_id=?", (task_id,)).fetchone() is None:
                raise ValidationError("task not found")
            current = self.db.execute("SELECT * FROM task_leases WHERE task_id=?", (task_id,)).fetchone()
            if current:
                current_expiry = datetime.fromisoformat(current["expires_at"])
                if current_expiry > now and current["owner"] != owner:
                    raise ConflictError("task lease is held by another worker")
                epoch = int(current["epoch"]) + 1
            else:
                epoch = 1
            lease = {
                "taskId": task_id,
                "epoch": epoch,
                "token": "lease_" + uuid.uuid4().hex,
                "owner": owner,
                "expiresAt": expires.isoformat(),
                "updatedAt": now.isoformat(),
            }
            self.db.execute(
                "INSERT INTO task_leases(task_id,epoch,token,owner,expires_at,updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(task_id) DO UPDATE SET epoch=excluded.epoch,token=excluded.token,owner=excluded.owner,expires_at=excluded.expires_at,updated_at=excluded.updated_at",
                (task_id, epoch, lease["token"], owner, lease["expiresAt"], lease["updatedAt"]),
            )
            return lease

    def validate_task_lease(self, task_id: str, token: str, epoch: int) -> None:
        with self._lock:
            row = self.db.execute("SELECT * FROM task_leases WHERE task_id=?", (task_id,)).fetchone()
            if not row or row["token"] != token or int(row["epoch"]) != int(epoch):
                raise ConflictError("stale task lease rejected")
            if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
                raise ConflictError("expired task lease rejected")

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self.db.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()]

    def set_pause(self, scope: str, paused: bool, actor_id: str) -> None:
        allowed = {"all", "dev", "model-calls", "content-generation", "content-publication"}
        if scope not in allowed:
            raise ValidationError("pause scope is invalid")
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO control_flags(scope,paused,updated_at,actor_id) VALUES(?,?,?,?) ON CONFLICT(scope) DO UPDATE SET paused=excluded.paused,updated_at=excluded.updated_at,actor_id=excluded.actor_id",
                (scope, int(paused), utc_now(), actor_id),
            )
            self._audit(actor_id, f"control.{ 'pause' if paused else 'resume' }", "accepted", {"scope": scope})

    def is_paused(self, scope: str) -> bool:
        with self._lock:
            rows = self.db.execute("SELECT scope FROM control_flags WHERE paused=1").fetchall()
            return any(row["scope"] in {"all", scope} for row in rows)

    def flags(self) -> dict[str, bool]:
        with self._lock:
            return {row["scope"]: bool(row["paused"]) for row in self.db.execute("SELECT scope,paused FROM control_flags")}

    def heartbeat(self, component: str, status: str, detail: str) -> None:
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO heartbeats VALUES(?,?,?,?) ON CONFLICT(component) DO UPDATE SET last_seen=excluded.last_seen,status=excluded.status,detail=excluded.detail",
                (component, utc_now(), status, detail),
            )

    def teams(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self.db.execute("SELECT * FROM teams ORDER BY id")]

    def usage_summary(self) -> dict[str, Any]:
        with self._lock:
            rows = self.db.execute(
                "SELECT ledger,status,COALESCE(SUM(input_tokens),0) input_tokens,COALESCE(SUM(output_tokens),0) output_tokens,COALESCE(SUM(estimated_usd),0) estimated_usd,COALESCE(SUM(actual_usd),0) actual_usd,COUNT(*) count FROM usage_ledger GROUP BY ledger,status"
            ).fetchall()
            return {
                "ledgers": [dict(row) for row in rows],
                "reservations": [dict(row) for row in self.db.execute("SELECT * FROM budget_reservations ORDER BY created_at DESC")],
                "subscription": {"status": "verified_for_codex_session", "model": "gpt-5.6-luna", "cost": "NOT_CONVERTED_TO_USD"},
                "api": {"status": "NOT_CONNECTED", "cost": None},
                "policy": {"unknownUsage": "HOLD_AND_BLOCK", "automaticBillingSwitch": False},
            }

    def daily_model_invocation_count(self, utc_date: str | None = None) -> int:
        """Shared bounded invocation count for content and source collection."""
        day = utc_date or utc_now()[:10]
        with self._lock:
            content = self.db.execute(
                "SELECT COUNT(*) FROM content_steps WHERE substr(updated_at,1,10)=? AND receipt_json IS NOT NULL",
                (day,),
            ).fetchone()[0] if self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='content_steps'"
            ).fetchone() else 0
            collection = self.db.execute(
                "SELECT COUNT(*) FROM source_collection_runs WHERE substr(updated_at,1,10)=? AND receipt_json IS NOT NULL",
                (day,),
            ).fetchone()[0]
            return int(content + collection)

    def start_collection_run(self, local_date: str, scheduled_for: str, trigger: str, model: str, reasoning: str) -> dict[str, Any]:
        if not local_date or not scheduled_for or trigger not in {"schedule", "manual"}:
            raise ValidationError("invalid source collection run")
        self.validate_model(model)
        now = utc_now()
        with self._lock, self.db:
            row = self.db.execute("SELECT * FROM source_collection_runs WHERE local_date=?", (local_date,)).fetchone()
            if row:
                value = dict(row)
                if value["status"] in {"SUCCEEDED", "BLOCKED", "UNKNOWN_RECEIPT"}:
                    return value
                self.db.execute(
                    "UPDATE source_collection_runs SET status='RUNNING',attempt=attempt+1,updated_at=?,error=NULL WHERE id=?",
                    (now, value["id"]),
                )
                return dict(self.db.execute("SELECT * FROM source_collection_runs WHERE id=?", (value["id"],)).fetchone())
            run = {
                "id": "collect_" + uuid.uuid4().hex[:20],
                "local_date": local_date,
                "scheduled_for": scheduled_for,
                "trigger": trigger,
                "status": "RUNNING",
                "model": model,
                "reasoning": reasoning,
                "attempt": 1,
                "item_count": 0,
                "brief_json": None,
                "receipt_json": None,
                "error": None,
                "detail_json": None,
                "started_at": now,
                "finished_at": None,
                "updated_at": now,
            }
            self.db.execute(
                "INSERT INTO source_collection_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(run.values()),
            )
            self._audit("system", "source-collection.start", "ACCEPTED", {"runId": run["id"], "localDate": local_date, "trigger": trigger})
            return run

    def save_collection_items(self, run_id: str, items: list[dict[str, Any]]) -> None:
        now = utc_now()
        with self._lock, self.db:
            if self.db.execute("SELECT 1 FROM source_collection_runs WHERE id=?", (run_id,)).fetchone() is None:
                raise ValidationError("source collection run not found")
            for item in items:
                item_id = "srcitem_" + uuid.uuid4().hex[:20]
                self.db.execute(
                    "INSERT INTO source_collection_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(run_id,url) DO UPDATE SET source_kind=excluded.source_kind,rank=excluded.rank,popularity_signal=excluded.popularity_signal,title=excluded.title,snippet=excluded.snippet,domain=excluded.domain,published_at=excluded.published_at,query=excluded.query,rights_status=excluded.rights_status,use_policy=excluded.use_policy,checked_at=excluded.checked_at,content_hash=excluded.content_hash",
                    (
                        item_id, run_id, item.get("sourceKind", "news"), int(item.get("rank", 0)), item.get("popularitySignal", "search-result-rank-proxy"),
                        item.get("title", ""), item.get("url", ""), item.get("snippet", ""), item.get("domain", ""), item.get("publishedAt"),
                        item.get("query", ""), item.get("rightsStatus", "UNVERIFIED"), item.get("usePolicy", "draft-research-only-until-rights-confirmed"),
                        item.get("checkedAt", now), item.get("contentHash", ""), now,
                    ),
                )
            self.db.execute("UPDATE source_collection_runs SET item_count=(SELECT COUNT(*) FROM source_collection_items WHERE run_id=?),updated_at=? WHERE id=?", (run_id, now, run_id))

    def finish_collection_run(
        self,
        run_id: str,
        status: str,
        error: str | None = None,
        brief: dict[str, Any] | None = None,
        receipt: dict[str, Any] | None = None,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if status not in {"SUCCEEDED", "BLOCKED", "UNKNOWN_RECEIPT"}:
            raise ValidationError("invalid source collection terminal state")
        now = utc_now()
        with self._lock, self.db:
            self.db.execute(
                "UPDATE source_collection_runs SET status=?,brief_json=?,receipt_json=?,error=?,detail_json=?,finished_at=?,updated_at=?,item_count=(SELECT COUNT(*) FROM source_collection_items WHERE run_id=?) WHERE id=?",
                (status, json.dumps(brief, ensure_ascii=False) if brief else None, json.dumps(receipt, ensure_ascii=False) if receipt else None, error, json.dumps(detail or {}, ensure_ascii=False), now, now, run_id, run_id),
            )
            if receipt:
                self.db.execute(
                    "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    ("usage_" + run_id, "codex_subscription", "codex-cli", receipt.get("model"), "CONFIRMED", receipt.get("input_tokens"), receipt.get("output_tokens"), None, None, "Daily source collection; subscription tokens, not USD", now),
                )
            row = self.db.execute("SELECT * FROM source_collection_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise ValidationError("source collection run not found")
            self._audit("system", "source-collection.finish", status, {"runId": run_id, "itemCount": row["item_count"], "error": error})
            return self._collection_row(row)

    def hold_collection_run(self, run_id: str, status: str, error: str) -> dict[str, Any]:
        if status not in {"WAITING_FOR_RUNNER", "WAITING_FOR_QUOTA"}:
            raise ValidationError("invalid source collection waiting state")
        now = utc_now()
        with self._lock, self.db:
            self.db.execute("UPDATE source_collection_runs SET status=?,error=?,updated_at=? WHERE id=?", (status, error[:500], now, run_id))
            row = self.db.execute("SELECT * FROM source_collection_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise ValidationError("source collection run not found")
            return self._collection_row(row)

    @staticmethod
    def _collection_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        value = dict(row)
        for key in ("brief_json", "receipt_json", "detail_json"):
            output = key[:-5] if key.endswith("_json") else key
            raw = value.pop(key, None)
            value[output] = json.loads(raw) if raw else None
        return value

    def latest_collection_run(self) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM source_collection_runs ORDER BY local_date DESC LIMIT 1").fetchone()
            return self._collection_row(row) if row else None

    def list_collection_runs(self, limit: int = 14) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM source_collection_runs ORDER BY local_date DESC LIMIT ?", (min(max(limit, 1), 60),)).fetchall()
            return [self._collection_row(row) for row in rows]

    def collection_items_for_run(self, run_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM source_collection_items WHERE run_id=? ORDER BY source_kind,rank LIMIT ?", (run_id, min(max(limit, 1), 60))).fetchall()
            return [dict(row) for row in rows]

    def find_collection_items(self, topic: str, limit: int = 5) -> list[dict[str, Any]]:
        words = [word for word in re.findall(r"[가-힣A-Za-z0-9]+", topic) if len(word) >= 2][:8]
        if not words:
            return []
        clauses = " OR ".join(["(i.title LIKE ? OR i.snippet LIKE ?)"] * len(words))
        params: list[Any] = []
        for word in words:
            needle = "%" + word.replace("%", "") + "%"
            params.extend([needle, needle])
        params.append(min(max(limit, 1), 20))
        with self._lock:
            rows = self.db.execute(
                "SELECT i.*,r.local_date,r.id AS collection_run_id FROM source_collection_items i JOIN source_collection_runs r ON r.id=i.run_id WHERE r.status='SUCCEEDED' AND (" + clauses + ") ORDER BY r.local_date DESC,i.rank LIMIT ?",
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def validate_model(self, model: str) -> None:
        allowed = {"gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"}
        if not isinstance(model, str) or "astra" in model.lower() or model not in allowed:
            raise ValidationError("model is denied or outside the resolved allowlist")

    def reserve_budget(self, reservation_id: str, ledger: str, scope: str, max_usd: float) -> dict[str, Any]:
        if max_usd < 0:
            raise ValidationError("reservation must be non-negative")
        if ledger not in {"mock", "codex_subscription", "approved_api"}:
            raise ValidationError("ledger is not allowlisted")
        if ledger == "approved_api":
            raise ValidationError("approved API ledger is not connected; reservation held and blocked")
        now = utc_now()
        with self._lock, self.db:
            existing = self.db.execute("SELECT * FROM budget_reservations WHERE id=?", (reservation_id,)).fetchone()
            if existing:
                return dict(existing)
            row = {
                "id": reservation_id,
                "ledger": ledger,
                "scope": scope,
                "max_usd": max_usd,
                "status": "HELD" if ledger == "codex_subscription" else "RESERVED",
                "settled_usd": None,
                "receipt_status": "UNKNOWN" if ledger == "codex_subscription" else "MOCK",
                "created_at": now,
                "updated_at": now,
            }
            self.db.execute("INSERT INTO budget_reservations VALUES(?,?,?,?,?,?,?,?,?)", tuple(row.values()))
            self._audit("system", "budget.reserve", row["status"], {"reservationId": reservation_id, "ledger": ledger, "maxUsd": max_usd})
            return row

    def reconcile_budget(self, reservation_id: str, receipt_status: str, actual_usd: float | None) -> dict[str, Any]:
        if receipt_status not in {"CONFIRMED", "UNKNOWN", "FAILED"}:
            raise ValidationError("receipt status is invalid")
        with self._lock, self.db:
            row = self.db.execute("SELECT * FROM budget_reservations WHERE id=?", (reservation_id,)).fetchone()
            if not row:
                raise ValidationError("reservation not found")
            status = "SETTLED" if receipt_status == "CONFIRMED" else "HELD" if receipt_status == "UNKNOWN" else "RELEASED"
            self.db.execute("UPDATE budget_reservations SET status=?,settled_usd=?,receipt_status=?,updated_at=? WHERE id=?", (status, actual_usd, receipt_status, utc_now(), reservation_id))
            return dict(self.db.execute("SELECT * FROM budget_reservations WHERE id=?", (reservation_id,)).fetchone())

    def save_memory(self, project_id: str, team_id: str, title: str, body: str, source_refs: list[str], task_id: str | None = None, expires_at: str | None = None) -> dict[str, Any]:
        if project_id != "blog-default":
            raise ValidationError("project is not allowlisted")
        if team_id not in TEAMS:
            raise ValidationError("memory team is not allowlisted")
        if not title or len(title) > 200 or not body or len(body) > 4000:
            raise ValidationError("memory title/body is invalid")
        if not isinstance(source_refs, list) or len(source_refs) > 20 or any(not isinstance(item, str) or len(item) > 300 for item in source_refs):
            raise ValidationError("memory source references are invalid")
        now = utc_now()
        with self._lock, self.db:
            version = self.db.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM team_memory WHERE project_id=? AND team_id=? AND status='CURRENT'",
                (project_id, team_id),
            ).fetchone()[0]
            self.db.execute("UPDATE team_memory SET status='SUPERSEDED',updated_at=? WHERE project_id=? AND team_id=? AND status='CURRENT'", (now, project_id, team_id))
            row = {
                "memoryId": "mem_" + uuid.uuid4().hex[:20],
                "projectId": project_id,
                "teamId": team_id,
                "taskId": task_id,
                "title": title,
                "body": body,
                "sourceRefs": source_refs,
                "version": version,
                "status": "CURRENT",
                "createdAt": now,
                "updatedAt": now,
                "expiresAt": expires_at,
            }
            self.db.execute(
                "INSERT INTO team_memory VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (row["memoryId"], project_id, team_id, task_id, title, body, json.dumps(source_refs, ensure_ascii=False), version, "CURRENT", now, now, expires_at),
            )
            return row

    def list_memory(self, project_id: str = "blog-default", team_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            query = "SELECT * FROM team_memory WHERE project_id=? AND status='CURRENT'"
            params: list[Any] = [project_id]
            if team_id:
                if team_id not in TEAMS:
                    raise ValidationError("memory team is not allowlisted")
                query += " AND team_id=?"
                params.append(team_id)
            query += " ORDER BY updated_at DESC LIMIT ?"
            params.append(min(max(limit, 1), 100))
            rows = self.db.execute(query, params).fetchall()
            result = []
            for row in rows:
                value = dict(row)
                value["sourceRefs"] = json.loads(value.pop("source_refs"))
                value["projectId"] = value.pop("project_id")
                value["teamId"] = value.pop("team_id")
                value["taskId"] = value.pop("task_id")
                value["memoryId"] = value.pop("memory_id")
                value["createdAt"] = value.pop("created_at")
                value["updatedAt"] = value.pop("updated_at")
                value["expiresAt"] = value.pop("expires_at")
                result.append(value)
            return result

    def daily_report(self, report_date: str | None = None) -> dict[str, Any]:
        report_date = report_date or datetime.now(timezone.utc).date().isoformat()
        with self._lock, self.db:
            counts = {row["state"]: row["count"] for row in self.db.execute("SELECT state,COUNT(*) count FROM owner_commands GROUP BY state")}
            task_counts = {row["status"]: row["count"] for row in self.db.execute("SELECT status,COUNT(*) count FROM tasks GROUP BY status")}
            report = {
                "date": report_date,
                "generatedAt": utc_now(),
                "source": "local-control-store",
                "commandsByState": counts,
                "tasksByState": task_counts,
                "usage": self.usage_summary(),
                "flags": self.flags(),
                "externalMonitor": "NOT_CONNECTED",
                "modelExecution": "DISABLED_UNTIL_APPROVAL",
                "publication": "NOT_CONNECTED",
            }
            self.db.execute(
                "INSERT INTO daily_reports(report_date,report_json,generated_at) VALUES(?,?,?) ON CONFLICT(report_date) DO UPDATE SET report_json=excluded.report_json,generated_at=excluded.generated_at",
                (report_date, json.dumps(report, ensure_ascii=False), report["generatedAt"]),
            )
            return report

    def policy(self) -> dict[str, Any]:
        with self._lock:
            row = self.db.execute("SELECT * FROM policy_state WHERE id=1").fetchone()
            value = json.loads(row["json"])
            value.update({"version": row["version"], "status": row["status"], "updatedAt": row["updated_at"]})
            return value

    def set_auto_publish(self, enabled: bool, actor: str = "owner") -> dict[str, Any]:
        """Change automatic publication only through an audited owner action."""
        with self._lock, self.db:
            row = self.db.execute("SELECT * FROM policy_state WHERE id=1").fetchone()
            policy = json.loads(row["json"])
            policy["autoPublishEnabled"] = bool(enabled)
            status = "OWNER_APPROVED" if enabled else "OWNER_DISABLED"
            version = int(row["version"]) + 1
            now = utc_now()
            self.db.execute(
                "UPDATE policy_state SET version=?,status=?,json=?,updated_at=? WHERE id=1",
                (version, status, json.dumps(policy, ensure_ascii=False), now),
            )
            self._audit(actor, "AUTO_PUBLISH_POLICY_CHANGED", "APPLIED", {
                "enabled": bool(enabled), "version": version, "scope": "content-publication"
            })
        return self.policy()

    def orchestration(self) -> dict[str, Any]:
        """Return the persisted, honest orchestration topology for Control.Web."""
        with self._lock:
            task_counts = self.db.execute("SELECT status,COUNT(*) count FROM tasks GROUP BY status").fetchall()
            command_counts = self.db.execute("SELECT state,COUNT(*) count FROM owner_commands GROUP BY state").fetchall()
            return {
                "mode": "MOCK_ONLY",
                "ready": False,
                "runner": "WAITING_FOR_RUNNER",
                "reason": "provider adapters and isolated DevRunner are not connected; work is accepted and persisted, not executed",
                "allowedModels": ["gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"],
                "deniedModels": ["astra"],
                "modelPolicy": [
                    {"model": "gpt-5.6-terra", "reasoning": "medium", "use": "기획·설계·개발·작성·독립 검수"},
                    {"model": "gpt-5.6-luna", "reasoning": "low", "use": "리서치·운영 검토·발행 준비"},
                ],
                "flow": [
                    {"id": "intake", "label": "업무 접수", "status": "READY"},
                    {"id": "plan", "label": "PM 계획·정책 gate", "status": "READY"},
                    {"id": "dispatch", "label": "팀 배정·mailbox", "status": "READY"},
                    {"id": "execute", "label": "모델/DevRunner 실행", "status": "NOT_CONNECTED"},
                    {"id": "verify", "label": "독립 QA·증적", "status": "WAITING_FOR_RUNNER"},
                    {"id": "report", "label": "결과·비용 보고", "status": "READY"},
                ],
                "teams": self.teams(),
                "taskCounts": {row["status"]: row["count"] for row in task_counts},
                "commandCounts": {row["state"]: row["count"] for row in command_counts},
                "limits": {"discussionMessages": 8, "maxCommandChars": 8000, "maxTeamMessageChars": 4000},
                "tasks": self.list_tasks()[:50],
            }

    def status(self) -> dict[str, Any]:
        with self._lock:
            counts = self.db.execute("SELECT state,COUNT(*) count FROM owner_commands GROUP BY state").fetchall()
            heartbeat = self.db.execute("SELECT * FROM heartbeats ORDER BY component").fetchall()
            return {
                "service": "control-plane",
                "version": "0.1.0",
                "runner": "MOCK_ONLY / WAITING_FOR_RUNNER",
                "database": str(self.path),
                "commandsByState": {row["state"]: row["count"] for row in counts},
                "flags": self.flags(),
                "heartbeats": [dict(row) for row in heartbeat],
                "externalMonitor": "NOT_CONNECTED",
                "publicAccess": False,
                "modelCalls": "DISABLED_UNTIL_POLICY_APPROVAL",
            }
