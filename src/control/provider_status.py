from __future__ import annotations

import os


def provider_status(runner_info: dict | None = None) -> list[dict]:
    """Return public-safe readiness; never expose bridge URLs or profile paths."""
    bridge_configured = bool(os.environ.get("ABF_CHAT_BRIDGE_URL", "").strip())
    cli_ready = bool((runner_info or {}).get("ready"))
    return [
        {
            "provider": "local",
            "status": "READY",
            "reason": "수집·저장·렌더·발행은 서버에서 처리합니다.",
            "capabilities": ["source_fetch", "render_check", "article_save", "article_publish"],
        },
        {
            "provider": "chat_web",
            "status": "UNAVAILABLE",
            "reason": "BRIDGE_CONFIGURED_BUT_LIVE_PROBE_REQUIRED" if bridge_configured else "BRIDGE_URL_NOT_CONFIGURED",
            "capabilities": ["draft_write", "document_write", "content_review", "image_generate", "image_review"],
        },
        {
            "provider": "codex_cli",
            "status": "CONFIGURED_BY_RUNNER" if cli_ready else "UNAVAILABLE",
            "reason": "코드 변경·기술 진단에만 사용하며 콘텐츠 신규 DAG의 fallback이 아닙니다." if cli_ready else "RUNNER_NOT_READY",
            "capabilities": ["code_change", "technical_diagnosis", "test_authoring"],
        },
    ]
