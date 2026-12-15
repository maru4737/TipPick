from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


def schedule_identity(moment: datetime) -> str:
    return moment.astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()


def collection_can_continue(providers: dict[str, str]) -> bool:
    """Local source collection does not depend on CLI or chat availability."""
    return providers.get("local") == "READY"


def dispatch_allowed_after_rollback(rollback_in_progress: bool) -> bool:
    return not rollback_in_progress
