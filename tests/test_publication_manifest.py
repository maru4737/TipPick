import unittest

from src.content.publication import PublicationError, publish_manifest, validate_manifest


def manifest(**changes):
    value = {
        "id": "man-1", "command_id": "cmd-1", "status": "READY", "contentHash": "content-1",
        "contentReview": {"verdict": "PASS", "contentRevisionHash": "content-1", "reviewerExecutionId": "qa-1", "completion": {"status": "CONFIRMED"}, "usage": {"status": "NOT_EXPOSED"}},
        "requiredImage": False, "images": [], "article": {"title": "Tip", "body": "body"},
    }
    value.update(changes)
    return value


class PublicationManifestTests(unittest.TestCase):
    def test_web_review_without_usage_can_publish(self):
        validate_manifest(manifest())

    def test_stale_content_review_rejected(self):
        with self.assertRaises(PublicationError):
            validate_manifest(manifest(contentHash="new"))

    def test_missing_required_image_rejected(self):
        with self.assertRaises(PublicationError):
            validate_manifest(manifest(requiredImage=True))

    def test_one_approved_image_is_not_enough(self):
        image = {"status": "APPROVED", "sha256": "image-1"}
        with self.assertRaises(PublicationError):
            validate_manifest(manifest(requiredImage=True, images=[image]))

    def test_two_approved_images_can_publish(self):
        images = [
            {"status": "APPROVED", "sha256": "image-1"},
            {"status": "APPROVED", "sha256": "image-2"},
        ]
        validate_manifest(manifest(requiredImage=True, imageMinimum=2, images=images))

    def test_crash_after_blog_commit_no_duplicate(self):
        manifest_value = manifest()
        committed = []

        def commit(value):
            committed.append("article-1")
            return {"articleId": "article-1", "publicPath": "/blog/tips/one"}

        first = publish_manifest(manifest_value, commit, lookup=lambda _: None)
        second = publish_manifest(manifest_value, commit, lookup=lambda _: first)
        self.assertEqual(first, second)
        self.assertEqual(len(committed), 1)

    def test_cancel_before_publish_rejected(self):
        with self.assertRaises(PublicationError):
            publish_manifest(manifest(status="CANCELLED"), lambda _: {})


if __name__ == "__main__":
    unittest.main()
