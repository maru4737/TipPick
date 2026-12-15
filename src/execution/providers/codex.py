from __future__ import annotations

from collections.abc import Callable

from ..contracts import CapabilityReport, CancelResult, ExecutionHandle, ExecutionObservation, ExecutionRequest


class CodexProvider:
    """Explicit development provider; no chat/API fallback is allowed."""

    def __init__(self, execute: Callable[[ExecutionRequest], dict] | None = None, profile_key: str = "development"):
        self._execute = execute
        self.profile_key = profile_key

    def capabilities(self) -> CapabilityReport:
        return CapabilityReport(
            provider="codex_cli", status="READY" if self._execute else "UNAVAILABLE",
            profile_key=self.profile_key, supports_text=True, supports_cancel=True,
            supports_recovery=True, model_identity_status="CONFIG_REQUIRED",
        )

    def submit(self, request: ExecutionRequest) -> ExecutionHandle:
        if self._execute is None:
            raise RuntimeError("codex provider is not configured")
        result = self._execute(request)
        setattr(self, "_last_result", result)
        return ExecutionHandle(request.execution_id, "codex_cli", request.execution_id)

    def poll(self, handle: ExecutionHandle) -> ExecutionObservation:
        result = getattr(self, "_last_result", None)
        if result is None:
            return ExecutionObservation(handle.execution_id, "WAITING_PROVIDER", None, [], None,
                                        {"channel": "codex_subscription", "status": "NOT_EXPOSED"}, "CODEX_RESULT_MISSING")
        return ExecutionObservation(handle.execution_id, "SUCCEEDED", result, [],
                                    {"status": "CONFIRMED", "evidenceRef": f"codex:{handle.execution_id}", "outputHash": "codex"},
                                    result.get("usage", {"channel": "codex_subscription", "status": "NOT_EXPOSED"}))

    def cancel(self, handle: ExecutionHandle) -> CancelResult:
        return CancelResult(True, False, f"codex:{handle.execution_id}")
