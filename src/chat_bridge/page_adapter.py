from __future__ import annotations

from typing import Any


class ChatPageAdapter:
    """Classifies observed UI state without guessing completion or model identity."""

    @staticmethod
    def classify_probe(observed: dict[str, Any]) -> dict[str, Any]:
        if not observed.get("logged_in", False):
            return {"status": "WAITING_LOGIN", "reason": "LOGIN_EXPIRED"}
        if not observed.get("mode"):
            return {"status": "UNAVAILABLE", "reason": "MODE_UNKNOWN"}
        if not observed.get("model_identity_verified", False):
            return {"status": "UNAVAILABLE", "reason": "MODEL_IDENTITY_UNVERIFIED"}
        return {"status": "READY", "reason": None}

    @staticmethod
    def is_completed(observed: dict[str, Any]) -> bool:
        return (
            observed.get("state") == "COMPLETED"
            and observed.get("response_stable") is True
            and observed.get("error") is None
        )
