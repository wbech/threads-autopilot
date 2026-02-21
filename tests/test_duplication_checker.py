"""Tests for duplication_checker.py."""

from src.duplication_checker import DuplicationChecker
from src.state import PostingRecord


def _record(content: str) -> PostingRecord:
    return PostingRecord(
        id="test",
        type="scheduled",
        status="posted",
        content=content,
    )


class TestExactMatch:
    def test_detects_exact_duplicate(self):
        checker = DuplicationChecker()
        history = [_record("Hello world")]
        is_dup, reason = checker.is_duplicate("Hello world", history)
        assert is_dup
        assert "Exact match" in reason

    def test_case_insensitive_match(self):
        checker = DuplicationChecker()
        history = [_record("Hello World")]
        is_dup, _ = checker.is_duplicate("hello world", history)
        assert is_dup

    def test_whitespace_normalized(self):
        checker = DuplicationChecker()
        history = [_record("Hello  world")]
        is_dup, _ = checker.is_duplicate("Hello world", history)
        assert is_dup

    def test_no_match_different_text(self):
        checker = DuplicationChecker()
        history = [_record("Hello world")]
        is_dup, _ = checker.is_duplicate("Completely different text", history)
        assert not is_dup


class TestSemanticSimilarity:
    def test_detects_similar_content(self):
        checker = DuplicationChecker(threshold=0.7)
        history = [
            _record(
                "Building a great product requires careful "
                "planning and months of dedicated preparation work"
            )
        ]
        is_dup, reason = checker.is_duplicate(
            "Great product building requires careful planning "
            "and months of dedicated preparation work",
            history,
        )
        assert is_dup
        assert "Semantic similarity" in reason

    def test_allows_different_content(self):
        checker = DuplicationChecker(threshold=0.85)
        history = [_record("I love building products with Python")]
        is_dup, _ = checker.is_duplicate(
            "The weather today is beautiful and sunny", history
        )
        assert not is_dup

    def test_empty_history_no_duplicate(self):
        checker = DuplicationChecker()
        is_dup, _ = checker.is_duplicate("Any text here", [])
        assert not is_dup

    def test_threshold_configurable(self):
        checker_strict = DuplicationChecker(threshold=0.99)
        checker_loose = DuplicationChecker(threshold=0.3)

        history = [
            _record(
                "Productivity tips and workflow advice for "
                "remote workers who want to improve"
            )
        ]
        text = (
            "Workflow tips and productivity advice for "
            "workers looking to improve their remote setup"
        )

        strict_dup, _ = checker_strict.is_duplicate(text, history)
        loose_dup, _ = checker_loose.is_duplicate(text, history)

        # Strict should pass, loose should catch it
        assert not strict_dup
        assert loose_dup
