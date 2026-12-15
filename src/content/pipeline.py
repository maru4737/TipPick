from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


KST = ZoneInfo("Asia/Seoul")


def daily_idempotency_key(day: date) -> str:
    return "content:" + day.isoformat()


def next_daily_run_utc(now_utc: datetime) -> datetime:
    local_now = now_utc.astimezone(KST)
    candidate = datetime.combine(local_now.date(), time(6, 0), tzinfo=KST)
    if local_now >= candidate:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


@dataclass(frozen=True)
class ContentPolicy:
    max_published_per_day: int = 3
    auto_publish: bool = False
    image_generation_enabled: bool = False
    initial_draft_only_days: int = 7
    timezone: str = "Asia/Seoul"

    def allows_auto_publish(self, risk: str, has_evidence: bool, review_passed: bool) -> bool:
        return self.auto_publish and risk == "low" and has_evidence and review_passed


@dataclass(frozen=True)
class ImageVersion:
    asset_id: str
    version: int
    parent_version: int | None
    creator_id: str
    sha256: str
    bytes_data: bytes
    prompt_hash: str
    status: str


@dataclass(frozen=True)
class ImageReview:
    asset_id: str
    version_sha256: str
    article_revision_id: str
    reviewer_id: str
    scores: dict[str, int]
    mandatory: dict[str, str]
    verdict: str
    issues: tuple[str, ...]

    @property
    def total_score(self) -> int:
        return sum(self.scores.values())


class ImageStudio:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def make_deterministic_diagram(self, asset_id: str, article_revision_id: str, title: str, creator_id: str, version: int = 1, parent: ImageVersion | None = None) -> ImageVersion:
        """Backward-compatible name for the situation illustration generator."""
        return self.make_situation_illustration(asset_id, article_revision_id, title, creator_id, scene_index=1, version=version, parent=parent)

    def make_situation_illustration(self, asset_id: str, article_revision_id: str, title: str, creator_id: str, scene_index: int = 1, version: int = 1, parent: ImageVersion | None = None) -> ImageVersion:
        if version > 3:
            raise ValueError("asset attempt cap reached")
        safe_title = re.sub(r"[<>]", "", title)[:80]
        lowered = safe_title.lower()
        if any(word in lowered for word in ("공부", "학습", "책", "노트")):
            scene = "study"
        elif any(word in lowered for word in ("세탁", "건조", "빨래")):
            scene = "laundry"
        elif any(word in lowered for word in ("우편", "영수증", "메일")):
            scene = "mail"
        elif any(word in lowered for word in ("냉장", "식품", "주방")):
            scene = "kitchen"
        elif any(word in lowered for word in ("정리", "수납", "현관")):
            scene = "organize"
        else:
            scene = "daily"
        accent = "#f59e0b" if scene_index % 2 else "#34d399"
        if scene == "study":
            details = f'<rect x="160" y="420" width="880" height="34" rx="17" fill="#8b5e3c"/><rect x="350" y="330" width="310" height="70" rx="8" fill="#f8fafc" transform="rotate(-5 505 365)"/><path d="M380 370h180M390 385h130" stroke="#94a3b8" stroke-width="10" stroke-linecap="round"/><circle cx="760" cy="205" r="54" fill="#f4c7a1"/><path d="M690 420c12-130 190-130 202 0" fill="#4f46e5"/><path d="M720 275l-40 120 220 0-40-120" fill="#60a5fa"/><path d="M895 415l105-86" stroke="#f59e0b" stroke-width="18" stroke-linecap="round"/><circle cx="895" cy="415" r="18" fill="{accent}"/>'
        elif scene == "laundry":
            details = f'<rect x="265" y="300" width="240" height="170" rx="28" fill="#bfdbfe"/><circle cx="385" cy="382" r="58" fill="#eff6ff" stroke="#2563eb" stroke-width="12"/><path d="M600 180v280M600 190h270" stroke="#64748b" stroke-width="12"/><path d="M690 190c0 95 90 95 90 0M805 190c0 95 90 95 90 0" fill="none" stroke="{accent}" stroke-width="28" stroke-linecap="round"/><path d="M180 520h850" stroke="#94a3b8" stroke-width="18" stroke-linecap="round"/>'
        elif scene == "mail":
            details = f'<rect x="230" y="300" width="700" height="180" rx="24" fill="#fef3c7"/><path d="M280 335h170l-85 70zM520 335h170l-85 70z" fill="#fff" stroke="#f59e0b" stroke-width="10"/><rect x="755" y="330" width="105" height="135" rx="8" fill="#fca5a5"/><path d="M780 365h55M780 390h55M780 415h35" stroke="#b91c1c" stroke-width="9" stroke-linecap="round"/><circle cx="980" cy="220" r="58" fill="{accent}"/><path d="M945 220h70M980 185v70" stroke="#fff" stroke-width="12" stroke-linecap="round"/>'
        elif scene == "kitchen":
            details = f'<rect x="250" y="130" width="300" height="390" rx="22" fill="#dbeafe"/><rect x="285" y="165" width="230" height="155" rx="12" fill="#eff6ff"/><rect x="285" y="350" width="230" height="135" rx="12" fill="#eff6ff"/><circle cx="470" cy="330" r="10" fill="#2563eb"/><rect x="690" y="350" width="250" height="110" rx="20" fill="#fef3c7"/><circle cx="750" cy="330" r="70" fill="#86efac"/><circle cx="850" cy="300" r="60" fill="#fca5a5"/><path d="M650 490h340" stroke="{accent}" stroke-width="20" stroke-linecap="round"/>'
        elif scene == "organize":
            details = f'<rect x="230" y="120" width="650" height="380" rx="18" fill="#fde68a"/><path d="M260 250h590M260 380h590" stroke="#92400e" stroke-width="18"/><rect x="300" y="165" width="120" height="70" rx="12" fill="#93c5fd"/><rect x="470" y="165" width="150" height="70" rx="12" fill="#86efac"/><rect x="680" y="165" width="110" height="70" rx="12" fill="#fca5a5"/><rect x="300" y="295" width="180" height="70" rx="12" fill="#f9a8d4"/><rect x="560" y="295" width="230" height="70" rx="12" fill="#c4b5fd"/><circle cx="980" cy="245" r="70" fill="{accent}"/><path d="M950 245l20 20 42-48" fill="none" stroke="#fff" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>'
        else:
            details = f'<rect x="250" y="365" width="700" height="110" rx="22" fill="#cbd5e1"/><circle cx="470" cy="260" r="74" fill="#f4c7a1"/><path d="M370 470c20-150 180-150 200 0" fill="#60a5fa"/><rect x="690" y="245" width="150" height="110" rx="16" fill="#fef3c7"/><path d="M720 280h90M720 310h60" stroke="#b45309" stroke-width="10" stroke-linecap="round"/><circle cx="940" cy="210" r="56" fill="{accent}"/><path d="M940 180v35l25 18" stroke="#fff" stroke-width="10" fill="none" stroke-linecap="round"/>'
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630"><defs><linearGradient id="bg" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#fff7ed"/><stop offset="1" stop-color="#dbeafe"/></linearGradient></defs><rect width="1200" height="630" fill="url(#bg)"/><circle cx="1040" cy="90" r="45" fill="#fde68a"/><path d="M90 520h1020" stroke="#334155" stroke-width="14" stroke-linecap="round"/>{details}</svg>'
        data = svg.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        path = self.root / f"{asset_id}-{digest}.svg"
        path.write_bytes(data)
        prompt_hash = hashlib.sha256(f"{title}|scene={scene_index}".encode()).hexdigest()
        return ImageVersion(asset_id, version, parent.version if parent else None, creator_id, digest, data, prompt_hash, "TECH_CHECK")

    def technical_check(self, version: ImageVersion, max_bytes: int = 8 * 1024 * 1024) -> bool:
        data = version.bytes_data
        if len(data) > max_bytes:
            return False
        if self.is_raster_image_bytes(data):
            return True
        if not data.startswith(b"<svg") and not data.startswith(b"<?xml"):
            return False
        if re.search(rb"<script|onload=|javascript:|<text\b", data, re.I):
            return False
        shapes = re.findall(rb"<(?:circle|ellipse|path|line|polygon|polyline|rect)\b", data, re.I)
        return len(shapes) >= 6 and len(set(re.findall(rb"<(circle|ellipse|path|line|polygon|polyline|rect)\b", data, re.I))) >= 2

    @staticmethod
    def is_situation_illustration_bytes(data: bytes) -> bool:
        if re.search(rb"<text\b|<script\b|onload=|javascript:", data, re.I):
            return False
        shapes = re.findall(rb"<(?:circle|ellipse|path|line|polygon|polyline|rect)\b", data, re.I)
        return data.startswith(b"<svg") and len(shapes) >= 6

    @staticmethod
    def is_raster_image_bytes(data: bytes) -> bool:
        """Accept only common raster signatures for image-provider outputs."""
        return (
            data.startswith(b"\x89PNG\r\n\x1a\n")
            or data.startswith(b"\xff\xd8\xff")
            or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")
        )

    def independent_review(self, version: ImageVersion, article_revision_id: str, reviewer_id: str, scores: dict[str, int], mandatory: dict[str, str], creator_id: str) -> ImageReview:
        if reviewer_id == creator_id:
            raise ValueError("creator cannot approve its own image")
        required = {"relevance", "accuracy", "visual", "readability", "rightsSafety"}
        if set(scores) != required or set(mandatory) != required:
            raise ValueError("all mandatory image checks are required")
        verdict = "APPROVED" if sum(scores.values()) >= 85 and all(value == "PASS" for value in mandatory.values()) else "FIX_REQUIRED"
        issues = () if verdict == "APPROVED" else ("mandatory quality gate failed",)
        return ImageReview(version.asset_id, version.sha256, article_revision_id, reviewer_id, scores, mandatory, verdict, issues)
