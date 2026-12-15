from __future__ import annotations

import hashlib
import json

from .journal import BridgeJournal
from .page_adapter import ChatPageAdapter
from src.execution.contracts import ExecutionObservation, ExecutionRequest


class BridgeServiceError(RuntimeError):
    pass


class BridgeService:
    def __init__(self, adapter, journal: BridgeJournal, owner: str = "bridge"):
        self.adapter = adapter
        self.journal = journal
        self.owner = owner
        self.journal.acquire_profile(owner)

    def probe(self) -> dict:
        """Expose only adapter capability metadata, never profile/session details."""
        return dict(self.adapter.probe())

    def process(self, request: ExecutionRequest, crash_after_submit: bool = False) -> ExecutionObservation:
        existing = self.journal.find_turn(request.execution_id)
        if existing and existing.get("submit_state") == "CANCELLED":
            return ExecutionObservation(request.execution_id, "CANCELLED", None, [], None,
                                        {"channel": "chat_web", "status": "NOT_APPLICABLE"}, "CANCELLED")
        if existing and existing.get("submit_state") == "COMPLETED" and existing.get("observation"):
            return self._observation(existing["observation"])

        probe = self.adapter.probe()
        if probe.get("status") == "WAITING_LOGIN":
            return ExecutionObservation(request.execution_id, "WAITING_LOGIN", None, [], None,
                                        {"channel": "chat_web", "status": "NOT_APPLICABLE"}, "LOGIN_EXPIRED")
        if probe.get("status") != "READY":
            return ExecutionObservation(request.execution_id, "WAITING_PROVIDER", None, [], None,
                                        {"channel": "chat_web", "status": "NOT_APPLICABLE"}, probe.get("reason", "BRIDGE_NOT_READY"))

        conversation_id = (existing or {}).get("conversation_id", f"conversation:{request.command_id}:{request.role}")
        marker = request.idempotency_key or f"{request.execution_id}:{request.input_hash}"
        if not existing:
            self.journal.mark_submitting(request.execution_id, marker, conversation_id)
            sent = self.adapter.submit(conversation_id, request.instruction, request.attachment_ids, marker)
            self.journal.mark_sent(request.execution_id, sent.get("message_ref"))
            if crash_after_submit:
                raise RuntimeError("simulated crash after submit")

        turn = self.adapter.observe(conversation_id, marker)
        if not ChatPageAdapter.is_completed(turn):
            return ExecutionObservation(request.execution_id, "WAITING_PROVIDER", None, [], None,
                                        {"channel": "chat_web", "status": "NOT_EXPOSED"}, "TURN_NOT_COMPLETE")
        output = {"text": turn.get("text", "")}
        output_hash = hashlib.sha256(json.dumps(output, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        observation = ExecutionObservation(
            request.execution_id, "SUCCEEDED", output, [],
            {"status": "CONFIRMED", "evidenceRef": turn.get("evidence_ref", f"turn:{turn.get('message_ref', 'unknown')}"), "outputHash": output_hash},
            {"channel": "chat_web", "status": "NOT_EXPOSED", "inputTokens": None, "outputTokens": None},
        )
        self.journal.mark_completed(request.execution_id, {
            "state": observation.state, "output": observation.output, "artifact_ids": observation.artifact_ids,
            "completion": observation.completion, "usage": observation.usage,
        })
        return observation

    @staticmethod
    def _observation(value: dict) -> ExecutionObservation:
        return ExecutionObservation(value["execution_id"], value["state"], value.get("output"), value.get("artifact_ids", []), value.get("completion"), value.get("usage", {}), value.get("failure_code"), value.get("next_attempt_at"))
