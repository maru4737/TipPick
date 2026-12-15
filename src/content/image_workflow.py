from __future__ import annotations


def validate_visual_review(review: dict, artifact_id: str, brief_hash: str, content_hash: str) -> None:
    required = ("verdict", "sha256", "briefHash", "contentRevisionHash", "reviewerExecutionId")
    if any(not review.get(field) for field in required):
        raise ValueError("visual review must contain artifact and revision evidence")
    if review["verdict"] != "PASS":
        raise ValueError("visual review is not approved")
    if review["sha256"] != artifact_id or review["briefHash"] != brief_hash or review["contentRevisionHash"] != content_hash:
        raise ValueError("visual review does not match current artifact or content revision")
    reviewer = str(review["reviewerExecutionId"])
    if "design" in reviewer.lower() or reviewer == artifact_id:
        raise ValueError("image generation and image QA must be independent")
