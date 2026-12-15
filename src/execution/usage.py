from __future__ import annotations

from .contracts import ExecutionObservation, ExecutionRequest


class UsageValidationError(ValueError):
    pass


VALID_CHANNELS = {"chat_web", "codex_subscription", "api_paid", "local"}
VALID_STATUSES = {"OBSERVED", "ESTIMATED", "NOT_EXPOSED", "NOT_APPLICABLE"}


def validate_usage(provider: str, usage: dict) -> None:
    if not isinstance(usage, dict):
        raise UsageValidationError("usage must be an object")
    channel = usage.get("channel")
    status = usage.get("status")
    if channel not in VALID_CHANNELS:
        raise UsageValidationError(f"unknown usage channel: {channel}")
    if status not in VALID_STATUSES:
        raise UsageValidationError(f"unknown usage status: {status}")
    expected = {"chat_web": "chat_web", "codex_cli": "codex_subscription", "local": "local"}.get(provider)
    if expected and channel != expected and not (provider == "codex_cli" and channel == "api_paid"):
        raise UsageValidationError(f"usage channel {channel} does not match provider {provider}")
    for field in ("inputTokens", "outputTokens"):
        if field in usage and usage[field] is not None and (not isinstance(usage[field], int) or usage[field] < 0):
            raise UsageValidationError(f"{field} must be a non-negative integer or null")
    if status == "NOT_EXPOSED" and (usage.get("inputTokens") is not None or usage.get("outputTokens") is not None):
        raise UsageValidationError("NOT_EXPOSED usage cannot contain token counts")


def validate_completion(request: ExecutionRequest, observation: ExecutionObservation) -> None:
    if observation.state != "SUCCEEDED":
        raise UsageValidationError("only SUCCEEDED observations can complete")
    completion = observation.completion
    if not isinstance(completion, dict) or completion.get("status") != "CONFIRMED":
        raise UsageValidationError("completion evidence is not confirmed")
    for field in ("evidenceRef", "outputHash"):
        if not completion.get(field):
            raise UsageValidationError(f"completion requires {field}")
    provider = "chat_web" if request.profile_key.startswith("web-") else ("codex_cli" if request.profile_key == "development" else "local")
    validate_usage(provider, observation.usage)
    if observation.usage.get("status") == "SEND_UNCERTAIN":
        raise UsageValidationError("send uncertainty is not a completed web turn")
