from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from .contracts import ExecutionHandle, ExecutionObservation, ExecutionRequest


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


class ExecutionStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def reserve(self, request: ExecutionRequest) -> ExecutionHandle:
        now = _iso(datetime.now(timezone.utc))
        request_json = json.dumps(request.to_dict(), ensure_ascii=False, sort_keys=True)
        request_hash = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
        existing = self.db.execute(
            "SELECT id, provider FROM provider_executions WHERE command_id=? AND step_key=? AND input_hash=? AND attempt=?",
            (request.command_id, request.step_key, request.input_hash, request.attempt),
        ).fetchone()
        if existing:
            return ExecutionHandle(existing[0], self.db.execute("SELECT provider FROM provider_executions WHERE id=?", (existing[0],)).fetchone()[0])
        provider = "chat_web" if request.profile_key.startswith("web-") else ("codex_cli" if request.profile_key == "development" else "local")
        try:
            self.db.execute(
                """INSERT INTO provider_executions
                (id, command_id, step_key, task_kind, role, provider, profile_key, route_version,
                 attempt, input_hash, request_json, state, deadline_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?)""",
                (request.execution_id, request.command_id, request.step_key, request.task_kind, request.role,
                 provider, request.profile_key, request.route_version, request.attempt, request.input_hash,
                 request_json, request.deadline_at, now, now),
            )
            self.db.execute(
                "INSERT INTO execution_outbox(execution_id, request_hash, state, created_at) VALUES (?, ?, 'PENDING', ?)",
                (request.execution_id, request_hash, now),
            )
            self.db.commit()
        except sqlite3.IntegrityError:
            self.db.rollback()
            row = self.db.execute(
                "SELECT id, provider FROM provider_executions WHERE command_id=? AND step_key=? AND input_hash=? AND attempt=?",
                (request.command_id, request.step_key, request.input_hash, request.attempt),
            ).fetchone()
            if not row:
                raise
            return ExecutionHandle(row[0], row[1])
        return ExecutionHandle(request.execution_id, provider)

    def claim(self, worker_id: str, now: datetime, ttl_seconds: int) -> dict | None:
        current = _iso(now)
        until = _iso(now + timedelta(seconds=ttl_seconds))
        self.db.execute("BEGIN IMMEDIATE")
        row = self.db.execute(
            """SELECT * FROM provider_executions
               WHERE ((state='PENDING' OR (state='RETRY_WAIT' AND (next_attempt_at IS NULL OR next_attempt_at<=?)))
                      OR (state='RUNNING' AND lease_until<=?))
               AND (lease_until IS NULL OR lease_until<=?)
               ORDER BY created_at LIMIT 1""",
            (current, current, current),
        ).fetchone()
        if not row:
            self.db.commit()
            return None
        epoch = row["lease_epoch"] + 1
        self.db.execute(
            "UPDATE provider_executions SET state='RUNNING', lease_owner=?, lease_epoch=?, lease_until=?, updated_at=? WHERE id=?",
            (worker_id, epoch, until, current, row["id"]),
        )
        self.db.commit()
        result = dict(row)
        result["execution_id"] = result["id"]
        result.update(lease_owner=worker_id, lease_epoch=epoch, lease_until=until, state="RUNNING")
        return result

    def renew(self, execution_id: str, epoch: int, now: datetime, ttl_seconds: int = 30) -> bool:
        cursor = self.db.execute(
            "UPDATE provider_executions SET lease_until=?, updated_at=? WHERE id=? AND state='RUNNING' AND lease_epoch=?",
            (_iso(now + timedelta(seconds=ttl_seconds)), _iso(now), execution_id, epoch),
        )
        self.db.commit()
        return cursor.rowcount == 1

    def apply_observation(self, observation: ExecutionObservation, epoch: int) -> bool:
        output_json = json.dumps(observation.output, ensure_ascii=False, sort_keys=True) if observation.output is not None else None
        completion_json = json.dumps(observation.completion, ensure_ascii=False, sort_keys=True) if observation.completion is not None else None
        usage_json = json.dumps(observation.usage, ensure_ascii=False, sort_keys=True)
        cursor = self.db.execute(
            """UPDATE provider_executions SET state=?, output_json=?, completion_json=?, usage_json=?,
               artifact_ids_json=?, failure_code=?, next_attempt_at=?, lease_owner=NULL, lease_until=NULL,
               updated_at=? WHERE id=? AND state='RUNNING' AND lease_epoch=?""",
            (observation.state, output_json, completion_json, usage_json, json.dumps(observation.artifact_ids),
             observation.failure_code, observation.next_attempt_at, _iso(datetime.now(timezone.utc)), observation.execution_id, epoch),
        )
        self.db.commit()
        return cursor.rowcount == 1
