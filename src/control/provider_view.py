from __future__ import annotations


def _summary(output) -> str:
    if isinstance(output, dict):
        return str(output.get("summary") or output.get("text") or output.get("title") or "결과가 기록되었습니다.")[:1600]
    return str(output or "결과가 아직 없습니다.")[:1600]


def execution_view(record: dict) -> dict:
    usage = record.get("usage") or {}
    status = usage.get("status")
    if status == "NOT_EXPOSED":
        usage_view = {"status": status, "label": "사용량 미제공"}
    elif usage.get("inputTokens") is None or usage.get("outputTokens") is None:
        usage_view = {"status": status or "UNKNOWN", "label": "사용량 확인 필요"}
    else:
        usage_view = {
            "status": status or "OBSERVED", "label": f"입력 {usage['inputTokens']:,} · 출력 {usage['outputTokens']:,} 토큰",
        }
    return {
        "provider": record.get("provider", "unknown"),
        "role": record.get("role", "unknown"),
        "stage": record.get("stage") or record.get("task_kind", "unknown"),
        "state": record.get("state", "UNKNOWN"),
        "summary": _summary(record.get("output")),
        "conversationRef": record.get("conversationRef") or record.get("conversation_ref"),
        "artifactRefs": list(record.get("artifactRefs") or record.get("artifact_ids") or []),
        "usage": usage_view,
    }


def summarize_provider_states(providers: list[dict]) -> dict:
    states = {item.get("provider"): item.get("status") for item in providers}
    available = [name for name, state in states.items() if state in {"READY", "CONFIGURED_BY_RUNNER"}]
    unavailable = [name for name, state in states.items() if state in {"UNAVAILABLE", "WAITING_LOGIN"}]
    if unavailable and available:
        overall = "PARTIAL_OUTAGE"
    elif unavailable:
        overall = "OUTAGE"
    else:
        overall = "READY"
    return {"status": overall, "localAvailable": states.get("local") == "READY", "available": available, "unavailable": unavailable}
