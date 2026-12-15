import unittest

from src.content.image_workflow import validate_visual_review


class ImageWorkflowTests(unittest.TestCase):
    def test_image_prompt_requires_situation_illustrations(self):
        from src.content.workflow import build_prompt
        prompt = build_prompt("image_generate", {"topic": "공부 마무리 3분"})
        self.assertIn("상황", prompt)
        self.assertIn("관련 사물", prompt)
        self.assertIn("글자만", prompt)
        self.assertIn("고품질", prompt)
        self.assertIn("캡션", prompt)

    def test_hash_only_review_rejected(self):
        with self.assertRaises(ValueError):
            validate_visual_review({"verdict": "PASS", "sha256": "a"}, "a", "brief", "content")

    def test_changed_derivative_invalidates_review(self):
        with self.assertRaises(ValueError):
            validate_visual_review({"verdict": "PASS", "sha256": "old", "briefHash": "brief", "contentRevisionHash": "content", "reviewerExecutionId": "qa"}, "new", "brief", "content")

    def test_review_requires_independent_reviewer(self):
        with self.assertRaises(ValueError):
            validate_visual_review({"verdict": "PASS", "sha256": "a", "briefHash": "brief", "contentRevisionHash": "content", "reviewerExecutionId": "design"}, "a", "brief", "content")


if __name__ == "__main__":
    unittest.main()
