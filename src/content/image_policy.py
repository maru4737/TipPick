"""Shared editorial contract for article image generation and rendering."""
from __future__ import annotations


IMAGE_GENERATION_CONTRACT = (
    "고품질의 서로 다른 이미지 2개를 만드세요. 각 이미지는 주제와 직접 관련된 실제 관련 상황, 사람의 행동, "
    "장소, 관련 사물의 관계와 결과가 한눈에 보이는 자연스러운 상황을 그린 편집용 일러스트 또는 사진풍 그림이어야 합니다. "
    "도형을 대충 이어 붙인 그림, 단색 배경, 글자만 넣은 카드, 제목·문장·설명만 넣은 카드, 글자 중심 SVG, 워터마크, "
    "같은 이미지를 색상만 바꾼 변형은 금지합니다. 이미지 안에 글자·제목·캡션·라벨을 넣지 마세요. "
    "두 이미지는 구도·행동·소품이 서로 달라야 하며 모바일 본문에서 잘리지 않도록 가로형 안전 여백을 둡니다."
)


def image_generation_prompt(topic: str, count: int = 2) -> str:
    return f"주제 {topic}에 대해 {count}개를 생성하세요. {IMAGE_GENERATION_CONTRACT}"


def image_alt(topic: str, index: int) -> str:
    """Return accessibility text; it is not used as a visible caption."""
    suffix = "관련 내용을 정리하는 모습" if index == 1 else "관련 내용을 실천하는 모습"
    return f"{topic} {suffix}"
