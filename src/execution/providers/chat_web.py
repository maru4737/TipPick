from __future__ import annotations

from ..contracts import CapabilityReport, CancelResult, ExecutionHandle, ExecutionObservation, ExecutionRequest


class ChatWebProvider:
    """Adapter for a separately supervised BrowserBridge; never falls back."""

    def __init__(self, bridge=None, profile_key: str = "web-text-instant"):
        self.bridge = bridge
        self.profile_key = profile_key
        self._requests: dict[str, ExecutionRequest] = {}

    def capabilities(self) -> CapabilityReport:
        if self.bridge is None:
            return CapabilityReport("chat_web", "UNAVAILABLE", self.profile_key, reason="BRIDGE_NOT_CONFIGURED")
        observed = self.bridge.probe()
        status = observed.get("status", "UNAVAILABLE")
        identity_status = observed.get("model_identity_status", "UNVERIFIED")
        if status == "READY" and identity_status != "VERIFIED":
            status = "UNAVAILABLE"
        return CapabilityReport(
            "chat_web", status, self.profile_key,
            supports_text=observed.get("supports_text", False),
            supports_images=observed.get("supports_images", False),
            supports_vision=observed.get("supports_vision", False),
            supports_attachments=observed.get("supports_attachments", False),
            supports_cancel=observed.get("supports_cancel", False),
            supports_recovery=observed.get("supports_recovery", False),
            model_identity_status=identity_status,
            evidence_ref=observed.get("evidence_ref"), reason=observed.get("reason"),
        )

    def submit(self, request: ExecutionRequest) -> ExecutionHandle:
        capability = self.capabilities()
        if capability.status != "READY":
            raise RuntimeError(capability.reason or "CHAT_BRIDGE_NOT_READY")
        self._requests[request.execution_id] = request
        return ExecutionHandle(request.execution_id, "chat_web", request.execution_id)

    def poll(self, handle: ExecutionHandle) -> ExecutionObservation:
        request = self._requests.get(handle.execution_id)
        if request is None or self.bridge is None:
            return ExecutionObservation(handle.execution_id, "WAITING_PROVIDER", None, [], None,
                                        {"channel": "chat_web", "status": "NOT_APPLICABLE"}, "CHAT_REQUEST_NOT_FOUND")
        return self.bridge.process(request)

    def cancel(self, handle: ExecutionHandle) -> CancelResult:
        if self.bridge is None:
            return CancelResult(True, False, None)
        self.bridge.journal.cancel(handle.execution_id)
        return CancelResult(True, True, f"chat_web:{handle.execution_id}")
