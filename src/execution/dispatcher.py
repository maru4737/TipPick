from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .contracts import ExecutionObservation, ExecutionRequest
from .store import ExecutionStore
from .usage import validate_completion
from src.content.workflow import REQUIRED_IMAGE_COUNT, build_prompt, build_workflow


class WorkflowDispatcher:
    """Small persistent dispatcher for new workflows; legacy runs are untouched."""

    def __init__(self, store: ExecutionStore, providers: dict):
        self.store = store
        self.providers = providers
        self.workflows: dict[str, tuple[dict, list[dict]]] = {}

    def start(self, command: dict, source_refs: list[str]) -> list[dict]:
        nodes = build_workflow(command, source_refs)
        self.workflows[command["id"]] = (command, nodes)
        self._reserve_ready(command["id"])
        return nodes

    def tick(self, now: datetime | None = None) -> int:
        now = now or datetime.now(timezone.utc)
        progressed = 0
        self._reserve_all_ready()
        claimed = self.store.claim("workflow-dispatcher", now, 30)
        if not claimed:
            return 0
        request = ExecutionRequest(**json.loads(claimed["request_json"]))
        provider = self.providers.get(claimed["provider"])
        if provider is None:
            observation = ExecutionObservation(request.execution_id, "WAITING_PROVIDER", None, [], None,
                                               {"channel": claimed["provider"], "status": "NOT_APPLICABLE"}, "PROVIDER_NOT_CONFIGURED")
        else:
            try:
                handle = provider.submit(request)
                observation = provider.poll(handle)
                if observation.state == "SUCCEEDED":
                    if request.task_kind == "image_generate" and len(observation.artifact_ids) < REQUIRED_IMAGE_COUNT:
                        observation = ExecutionObservation(
                            request.execution_id, "FAILED", None, observation.artifact_ids, observation.completion,
                            observation.usage, "IMAGE_COUNT_BELOW_MINIMUM",
                        )
                    else:
                        validate_completion(request, observation)
            except Exception as exc:
                observation = ExecutionObservation(request.execution_id, "FAILED", None, [], None,
                                                   {"channel": claimed["provider"], "status": "NOT_APPLICABLE"}, type(exc).__name__)
        if self.store.apply_observation(observation, claimed["lease_epoch"]):
            progressed = 1
            self._reserve_ready(claimed["command_id"])
        return progressed

    def _reserve_all_ready(self) -> None:
        for command_id in self.workflows:
            self._reserve_ready(command_id)

    def _reserve_ready(self, command_id: str) -> None:
        command, nodes = self.workflows[command_id]
        for node in nodes:
            existing = self.store.db.execute("SELECT state FROM provider_executions WHERE command_id=? AND step_key=? ORDER BY attempt DESC LIMIT 1", (command_id, node["step_key"])).fetchone()
            if existing:
                continue
            dependencies_ok = True
            for dependency in node["dependencies"]:
                dep = self.store.db.execute("SELECT state FROM provider_executions WHERE command_id=? AND step_key=? ORDER BY attempt DESC LIMIT 1", (command_id, dependency)).fetchone()
                if not dep or dep[0] != "SUCCEEDED":
                    dependencies_ok = False
                    break
            if not dependencies_ok:
                continue
            provider = node["provider"]
            route_version = "chat-v1" if provider == "chat_web" else ("cli-v1" if provider == "codex_cli" else "local-v1")
            profile_key = {"chat_web": "web-text-instant", "codex_cli": "development", "local": node["task_kind"]}[provider]
            input_hash = hashlib.sha256(json.dumps({"command": command, "step": node}, sort_keys=True).encode()).hexdigest()
            request = ExecutionRequest(
                execution_id=f"{command_id}:{node['step_key']}:1", command_id=command_id,
                step_key=node["step_key"], task_kind=node["task_kind"], role=node["role"], attempt=1,
                input_hash=input_hash, route_version=route_version, profile_key=profile_key,
                instruction=build_prompt(node["task_kind"], command), context=command,
                attachment_ids=[], schema_version="1", idempotency_key=f"{command_id}:{node['step_key']}:{input_hash}",
                deadline_at=None,
            )
            self.store.reserve(request)
