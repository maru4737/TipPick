from __future__ import annotations

import json
from pathlib import Path


class BridgeJournal:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"profile_owner": None, "turns": {}}

    def _save(self) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        temporary.replace(self.path)

    def acquire_profile(self, owner: str) -> None:
        current = self.data.get("profile_owner")
        if current and current != owner:
            from .service import BridgeServiceError
            raise BridgeServiceError("CHAT_PROFILE_BUSY")
        self.data["profile_owner"] = owner
        self._save()

    def mark_submitting(self, execution_id: str, marker: str, conversation_id: str) -> None:
        self.data["turns"].setdefault(execution_id, {
            "execution_id": execution_id, "marker": marker, "conversation_id": conversation_id,
            "submit_state": "SUBMITTING",
        })
        self._save()

    def mark_sent(self, execution_id: str, message_ref: str | None) -> None:
        self.data["turns"].setdefault(execution_id, {})["submit_state"] = "SENT"
        self.data["turns"][execution_id]["message_ref"] = message_ref
        self._save()

    def mark_completed(self, execution_id: str, observation: dict) -> None:
        self.data["turns"].setdefault(execution_id, {})["observation"] = observation
        self.data["turns"][execution_id]["submit_state"] = "COMPLETED"
        self._save()

    def cancel(self, execution_id: str) -> None:
        self.data["turns"].setdefault(execution_id, {})["submit_state"] = "CANCELLED"
        self._save()

    def find_turn(self, execution_id: str) -> dict | None:
        return self.data.get("turns", {}).get(execution_id)
