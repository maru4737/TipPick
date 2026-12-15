from __future__ import annotations


class PublicationError(ValueError):
    pass


REQUIRED_IMAGE_COUNT = 2

def validate_manifest(manifest: dict) -> None:
    if manifest.get("status") != "READY":
        raise PublicationError("manifest is not ready for publication")
    content_hash = manifest.get("contentHash")
    article = manifest.get("article") or {}
    if not content_hash or not article.get("title") or not article.get("body"):
        raise PublicationError("manifest is missing article content")
    review = manifest.get("contentReview") or {}
    if review.get("verdict") != "PASS" or review.get("contentRevisionHash") != content_hash:
        raise PublicationError("content review does not match current revision")
    if review.get("reviewerExecutionId") == manifest.get("writerExecutionId"):
        raise PublicationError("writer and reviewer must be independent")
    completion = review.get("completion") or {}
    if completion.get("status") != "CONFIRMED":
        raise PublicationError("content review completion is not confirmed")
    if manifest.get("requiredImage"):
        images = manifest.get("images") or []
        minimum = int(manifest.get("imageMinimum") or REQUIRED_IMAGE_COUNT)
        if len(images) < minimum:
            raise PublicationError(f"at least {minimum} approved images are required")
        if any(image.get("status") != "APPROVED" or not image.get("sha256") for image in images):
            raise PublicationError("required images are not independently approved")


def publish_manifest(manifest: dict, commit, lookup=None) -> dict:
    if manifest.get("status") == "CANCELLED":
        raise PublicationError("cancelled manifest cannot be published")
    if manifest.get("status") == "PUBLISHED" and manifest.get("publication"):
        return manifest["publication"]
    if lookup:
        existing = lookup(manifest.get("id"))
        if existing:
            manifest["status"] = "PUBLISHED"
            manifest["publication"] = existing
            return existing
    validate_manifest(manifest)
    publication = commit(manifest)
    manifest["status"] = "PUBLISHED"
    manifest["publication"] = publication
    return publication
