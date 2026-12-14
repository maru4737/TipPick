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
        if version > 3:
            raise ValueError("asset attempt cap reached")
        safe_title = html.escape(re.sub(r"[<>]", "", title)[:80])
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630"><rect width="1200" height="630" fill="#0f172a"/><text x="80" y="300" fill="#e2e8f0" font-size="44" font-family="sans-serif">{safe_title}</text><text x="80" y="380" fill="#67e8f9" font-size="24" font-family="sans-serif">꿀통 오늘팁 · 한눈에 보기</text></svg>'
        data = svg.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        path = self.root / f"{asset_id}-{digest}.svg"
        path.write_bytes(data)
        return ImageVersion(asset_id, version, parent.version if parent else None, creator_id, digest, data, hashlib.sha256(title.encode()).hexdigest(), "TECH_CHECK")

    def technical_check(self, version: ImageVersion, max_bytes: int = 8 * 1024 * 1024) -> bool:
        if len(version.bytes_data) > max_bytes or not version.bytes_data.startswith(b"<svg") and not version.bytes_data.startswith(b"<?xml"):
            return False
        if re.search(rb"<script|onload=|javascript:", version.bytes_data, re.I):
            return False
        return True

    def independent_review(self, version: ImageVersion, article_revision_id: str, reviewer_id: str, scores: dict[str, int], mandatory: dict[str, str], creator_id: str) -> ImageReview:
        if reviewer_id == creator_id:
            raise ValueError("creator cannot approve its own image")
        required = {"relevance", "accuracy", "visual", "readability", "rightsSafety"}
        if set(scores) != required or set(mandatory) != required:
            raise ValueError("all mandatory image checks are required")
        verdict = "APPROVED" if sum(scores.values()) >= 85 and all(value == "PASS" for value in mandatory.values()) else "FIX_REQUIRED"
        issues = () if verdict == "APPROVED" else ("mandatory quality gate failed",)
        return ImageReview(version.asset_id, version.sha256, article_revision_id, reviewer_id, scores, mandatory, verdict, issues)
