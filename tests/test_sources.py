from __future__ import annotations

import unittest
from unittest.mock import patch

from src.content.sources import SOURCES, _search_query, fetch_source, select_source


class SourceDiscoveryTests(unittest.TestCase):
    def test_marriage_support_topic_selects_official_government_source(self) -> None:
        source = select_source("내년에 결혼하면 100만원 준다는 내용으로 글을 만들어줘")
        self.assertEqual(source["url"], SOURCES["marriage-support-2027"])
        self.assertEqual(source["publisher"], "고용노동부")

    def test_everyday_food_storage_topic_selects_lifestyle_reference(self) -> None:
        source = select_source("냉장고 속 식품을 어디에 보관할지 정리하는 일상 팁 글을 만들어줘")
        self.assertEqual(source["url"], SOURCES["food-fridge-storage"])
        self.assertEqual(source["publisher"], "식품안전나라")
        self.assertFalse(source["use_allowed"])

    def test_unknown_low_risk_topic_becomes_search_plan(self) -> None:
        source = select_source("주말에 집에서 해본 정리 꿀팁으로 글을 만들어줘")
        self.assertEqual(source["source_type"], "search")
        self.assertEqual(source["discovery"], "bounded-web-search")
        self.assertIn("정리 꿀팁", source["query"])

    def test_owner_url_is_kept_as_community_reference(self) -> None:
        source = select_source("이 링크의 사용자 꿀팁을 요약해줘 https://example.com/not-official")
        self.assertEqual(source["source_type"], "community")
        self.assertFalse(source["use_allowed"])

    def test_search_results_are_recorded_without_requiring_official_domain(self) -> None:
        results = [
            {"url": "https://community.example/tip", "title": "사용자 정리 팁", "snippet": "서랍을 나누어 정리하면 찾기 쉽습니다."},
            {"url": "https://blog.example/tip", "title": "주말 정리 경험", "snippet": "작은 구역부터 시작한 경험입니다."},
        ]
        with patch("src.content.sources.search_web", return_value=results):
            source = fetch_source("주말에 집에서 해본 정리 꿀팁으로 글을 만들어줘")
        self.assertEqual(source["source_type"], "search")
        self.assertEqual(source["url"], results[0]["url"])
        self.assertIn("사용자 정리 팁", source["text"])
        self.assertFalse(source["use_allowed"])

    def test_search_query_extracts_topic_from_routing_instructions(self) -> None:
        request = "새 콘텐츠를 만들어줘. 주제는 ‘겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁’으로 해줘. PM이 각 팀에 배정해. 자동 공개는 하지 말고."
        self.assertEqual(_search_query(request), "겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁")

    def test_source_selection_ignores_incidental_json_routing_word(self) -> None:
        request = "JSON 처리로 새 콘텐츠 1건을 다시 제작해줘. 주제는 ‘겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁’이야. PM부터 모든 팀을 진행해."
        source = select_source(request)
        self.assertEqual(source["source_type"], "search")
        self.assertEqual(source["query"], "겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁")

    def test_search_query_extracts_leading_topic_before_workflow(self) -> None:
        request = (
            "겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁에 대한 새 글을 1건 만들어줘. "
            "주제 문장만 검색하고, PM이 설계·조사·작성·검수·등록을 순서대로 진행해줘."
        )
        self.assertEqual(_search_query(request), "겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁")

    def test_supplemental_search_query_overrides_workflow_text(self) -> None:
        request = (
            "겨울철 실내 건조 때 빨래 냄새를 줄이는 생활 팁에 대한 새 글을 만들어줘.\n"
            "추가 검색어: 실내 빨래 냄새 원인 예방 세탁 건조 환기"
        )
        self.assertEqual(_search_query(request), "실내 빨래 냄새 원인 예방 세탁 건조 환기")


if __name__ == "__main__":
    unittest.main()
