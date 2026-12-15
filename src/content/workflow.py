from __future__ import annotations

import hashlib
import json

from .image_policy import IMAGE_GENERATION_CONTRACT, image_generation_prompt

REQUIRED_IMAGE_COUNT = 2

def build_workflow(command: dict, source_refs: list[str]) -> list[dict]:
    content_kind = command.get("kind", "content")
    publish = bool(command.get("publish", False)) and content_kind == "content"
    image_required = content_kind == "content"
    nodes = [{"step_key": "source_fetch", "task_kind": "source_fetch", "role": "research", "provider": "local", "dependencies": [], "input_refs": source_refs, "image_requirement": False, "instance_key": None}]
    previous = "source_fetch"
    if source_refs:
        nodes.append({"step_key": "source_brief", "task_kind": "source_brief", "role": "research", "provider": "chat_web", "dependencies": [previous], "input_refs": source_refs, "image_requirement": False, "instance_key": f"{command['id']}:research"})
        previous = "source_brief"
    nodes.append({"step_key": "content_plan", "task_kind": "content_plan", "role": "pm", "provider": "chat_web", "dependencies": [previous], "input_refs": source_refs, "image_requirement": image_required, "image_minimum": REQUIRED_IMAGE_COUNT if image_required else 0, "instance_key": f"{command['id']}:pm"})
    if content_kind == "document":
        nodes.append({"step_key": "document_write", "task_kind": "document_write", "role": "content", "provider": "chat_web", "dependencies": ["content_plan"], "input_refs": [], "image_requirement": False, "instance_key": f"{command['id']}:content"})
        return nodes
    nodes.extend([
        {"step_key": "draft_write", "task_kind": "draft_write", "role": "content", "provider": "chat_web", "dependencies": ["content_plan"], "input_refs": [], "image_requirement": image_required, "image_minimum": REQUIRED_IMAGE_COUNT if image_required else 0, "instance_key": f"{command['id']}:content"},
        {"step_key": "image_generate", "task_kind": "image_generate", "role": "design", "provider": "chat_web", "dependencies": ["content_plan"], "input_refs": [], "image_requirement": True, "image_minimum": REQUIRED_IMAGE_COUNT, "instance_key": f"{command['id']}:design"},
        {"step_key": "content_review", "task_kind": "content_review", "role": "qa-security", "provider": "chat_web", "dependencies": ["draft_write"], "input_refs": [], "image_requirement": True, "image_minimum": REQUIRED_IMAGE_COUNT, "instance_key": f"{command['id']}:qa-security"},
        {"step_key": "image_review", "task_kind": "image_review", "role": "image-qa", "provider": "chat_web", "dependencies": ["image_generate"], "input_refs": [], "image_requirement": True, "image_minimum": REQUIRED_IMAGE_COUNT, "instance_key": f"{command['id']}:image-qa"},
        {"step_key": "render_check", "task_kind": "render_check", "role": "system", "provider": "local", "dependencies": ["content_review", "image_review"], "input_refs": [], "image_requirement": True, "image_minimum": REQUIRED_IMAGE_COUNT, "instance_key": None},
        {"step_key": "article_save", "task_kind": "article_save", "role": "system", "provider": "local", "dependencies": ["render_check"], "input_refs": [], "image_requirement": False, "instance_key": None},
    ])
    if publish:
        nodes.append({"step_key": "article_publish", "task_kind": "article_publish", "role": "system", "provider": "local", "dependencies": ["article_save"], "input_refs": [], "image_requirement": False, "instance_key": None})
    return nodes


def dependents_for(nodes: list[dict], step_key: str) -> set[str]:
    result: set[str] = set()
    pending = {step_key}
    while pending:
        current = pending.pop()
        for node in nodes:
            if current in node.get("dependencies", []) and node["step_key"] not in result:
                result.add(node["step_key"])
                pending.add(node["step_key"])
    return result


def build_prompt(task_kind: str, context: dict) -> str:
    topic = context.get("topic", "")
    if task_kind == "content_plan":
        return f"주제 {topic}의 독자, 목차, 핵심 팁, 서로 다른 상황을 보여주는 이미지 brief {REQUIRED_IMAGE_COUNT}개를 기획하세요. 확인하지 않은 사실은 단정하지 마세요."
    if task_kind in {"draft_write", "document_write"}:
        return f"주제 {topic}에 대해 한국어로 읽기 쉬운 초안을 작성하세요. 과장 표현을 피하고 출처가 제공된 경우에만 첨부하세요."
    if task_kind == "image_generate":
        return image_generation_prompt(topic, REQUIRED_IMAGE_COUNT)
    if task_kind == "image_review":
        return f"첨부된 실제 이미지 {REQUIRED_IMAGE_COUNT}개를 독립적으로 시각 검수하세요. {IMAGE_GENERATION_CONTRACT} 이미지 안의 글자·캡션·라벨과 중복 구도도 불합격 사유로 확인하고, 관련성·가독성·안전성·권리를 모두 통과할 때만 PASS를 반환하세요."
    if task_kind == "content_review":
        return "본문의 사실성, 안전성, 가독성, 중복을 독립 검수하고 수정할 문장을 구체적으로 제시하세요."
    return f"작업 {task_kind}을(를) 처리하세요. 입력 자료를 벗어난 주장을 만들지 마세요."
