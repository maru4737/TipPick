"""Cron entrypoint for one idempotent 06:00 KST lifestyle-content request."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from src.content.image_policy import IMAGE_GENERATION_CONTRACT


KST = ZoneInfo("Asia/Seoul")


def build_payload(day: str) -> dict:
    return {
        "clientRequestId": f"cron-daily-content-{day}",
        "targetTeam": "pm",
        "priorityHint": "normal",
        "requestKind": "content_run",
        "text": (
            f"{day} 오전 생활 콘텐츠 1건을 만들어줘. 뉴스·블로그·커뮤니티 수집 자료와 확인 가능한 참고자료를 바탕으로 "
            "정리·수납·식재료·소비생활처럼 일상에 바로 쓰는 주제를 우선해줘. 컴퓨터·개발 주제는 제외하고, "
            "PM이 기획·리서치·작성·독립 검수·저장까지 각 팀에 배정해 진행해줘. 출처와 이용 조건이 확인되지 않으면 "
            "공개하지 말고 검수 초안으로 보관해줘. 기존 안건과 연결하지 않는 새 안건으로 처리해줘. "
            "이미지팀은 아래 공통 이미지 계약을 사용하고, 이미지 설명을 본문에 visible 캡션으로 노출하지 마세요: "
            + IMAGE_GENERATION_CONTRACT
        ),
    }


def post_json(base_url: str, path: str, payload: dict) -> tuple[int, dict]:
    request = Request(
        base_url.rstrip("/") + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body)
        except json.JSONDecodeError:
            detail = {"error": body[:500]}
        return exc.code, detail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit the daily lifestyle content request to Control.Web")
    parser.add_argument("--base-url", default="http://127.0.0.1:8731")
    parser.add_argument("--day", help="KST date YYYY-MM-DD; defaults to current KST date")
    args = parser.parse_args(argv)
    day = args.day or datetime.now(KST).date().isoformat()
    try:
        collection_status, collection = post_json(args.base_url, "/control/collection/run", {"force": True})
        command_status, command = post_json(args.base_url, "/control/commands", build_payload(day))
    except (URLError, TimeoutError, OSError) as exc:
        print(json.dumps({"status": "CONTROL_UNAVAILABLE", "error": str(exc)[:500]}, ensure_ascii=False), file=sys.stderr)
        return 75
    result = {
        "status": "ACCEPTED" if command_status in (200, 202) else "FAILED",
        "day": day,
        "collectionHttpStatus": collection_status,
        "collection": collection,
        "commandHttpStatus": command_status,
        "command": command,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ACCEPTED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
