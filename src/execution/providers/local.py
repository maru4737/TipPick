from __future__ import annotations

from collections.abc import Callable

from ..contracts import CapabilityReport, CancelResult, ExecutionHandle, ExecutionObservation, ExecutionRequest


class LocalProvider:
    """Deterministic server-side work; it never consumes a model allowance."""

    def __init__(self, execute: Callable[[ExecutionRequest], dict] | None = None):
        self._execute = execute

    def capabilities(self) -> CapabilityReport:
        return CapabilityReport(
            provider="local", status="READY", profile_key="local",
            supports_text=True, supports_attachments=True, supports_cancel=True,
            supports_recovery=True, model_identity_status="NOT_APPLICABLE",
        )

    def submit(self, request: ExecutionRequest) -> ExecutionHandle:
        if self._execute is None:
            raise RuntimeError("local provider has no executor")
        result = self._execute(request)
        setattr(self, "_last_result", result)
        return ExecutionHandle(request.execution_id, "local", request.execution_id)

    def poll(self, handle: ExecutionHandle) -> ExecutionObservation:
        result = getattr(self, "_last_result", None)
        if result is None:
            return ExecutionObservation(handle.execution_id, "WAITING_PROVIDER", None, [], None,
                                        {"channel": "local", "status": "NOT_APPLICABLE"}, "LOCAL_RESULT_MISSING")
        return ExecutionObservation(handle.execution_id, "SUCCEEDED", result, [],
                                    {"status": "CONFIRMED", "evidenceRef": f"local:{handle.execution_id}", "outputHash": "local"},
                                    {"channel": "local", "status": "NOT_APPLICABLE"})

    def cancel(self, handle: ExecutionHandle) -> CancelResult:
        return CancelResult(True, True, f"local:{handle.execution_id}")
