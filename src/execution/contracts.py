from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class CapabilityReport:
    provider: str
    status: str
    profile_key: str
    supports_text: bool = False
    supports_images: bool = False
    supports_vision: bool = False
    supports_attachments: bool = False
    supports_cancel: bool = False
    supports_recovery: bool = False
    model_identity_status: str = "UNVERIFIED"
    observed_at: str | None = None
    evidence_ref: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionRequest:
    execution_id: str
    command_id: str
    step_key: str
    task_kind: str
    role: str
    attempt: int
    input_hash: str
    route_version: str
    profile_key: str
    instruction: str
    context: dict[str, Any] = field(default_factory=dict)
    attachment_ids: list[str] = field(default_factory=list)
    schema_version: str = "1"
    idempotency_key: str = ""
    deadline_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionHandle:
    execution_id: str
    provider: str
    external_ref: str | None = None


@dataclass(frozen=True)
class ExecutionObservation:
    execution_id: str
    state: str
    output: dict[str, Any] | None
    artifact_ids: list[str]
    completion: dict[str, Any] | None
    usage: dict[str, Any]
    failure_code: str | None = None
    next_attempt_at: str | None = None


@dataclass(frozen=True)
class CancelResult:
    local_cancelled: bool
    provider_cancel_confirmed: bool
    evidence_ref: str | None = None


class Provider(Protocol):
    def capabilities(self) -> CapabilityReport: ...
    def submit(self, request: ExecutionRequest) -> ExecutionHandle: ...
    def poll(self, handle: ExecutionHandle) -> ExecutionObservation: ...
    def cancel(self, handle: ExecutionHandle) -> CancelResult: ...
