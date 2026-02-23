"""Tests for quote_engine.py."""

from unittest.mock import MagicMock

from src.duplication_checker import DuplicationChecker
from src.quote_engine import QuoteEngine


class TestQuoteEngine:
    def _make_engine(self, state, dry_run=False):
        threads = MagicMock()
        threads.user_id = "own_123"
        threads.search.return_value = [
            {
                "id": "quotable_1",
                "username": "great_runner",
                "text": "Training is about consistency, not perfection.",
            }
        ]
        threads.get_post_insights.return_value = {"likes": 15, "replies": 5}
        threads.quote_post.return_value = "quote_media_id"

        gemini = MagicMock()
        gemini.generate_quote_commentary.return_value = (
            "This is exactly right. Consistency builds the base that speed builds on."
        )

        dedup = DuplicationChecker(threshold=0.85)

        return QuoteEngine(
            threads=threads,
            gemini=gemini,
            state=state,
            dedup=dedup,
            keywords=["training plan", "marathon"],
            max_quotes_per_day=1,
            min_likes_to_quote=5,
            dry_run=dry_run,
            run_id="test",
        )

    def test_posts_quote_for_quality_post(self, state):
        engine = self._make_engine(state)
        result = engine.run()

        assert result is not None
        assert result.type == "quote"
        assert result.status == "posted"
        engine.threads.quote_post.assert_called_once()

    def test_dry_run_does_not_post(self, state):
        engine = self._make_engine(state, dry_run=True)
        result = engine.run()

        assert result is not None
        assert result.status == "dry_run"
        engine.threads.quote_post.assert_not_called()

    def test_skips_when_no_candidates(self, state):
        engine = self._make_engine(state)
        engine.threads.search.return_value = []
        result = engine.run()
        assert result is None

    def test_skips_low_engagement_posts(self, state):
        engine = self._make_engine(state)
        engine.threads.get_post_insights.return_value = {"likes": 1, "replies": 0}
        result = engine.run()
        assert result is None

    def test_skips_when_gemini_returns_none(self, state):
        engine = self._make_engine(state)
        engine.gemini.generate_quote_commentary.return_value = None
        result = engine.run()
        assert result is None

    def test_budget_exhausted(self, state):
        engine = self._make_engine(state)
        # Post one quote first
        engine.run()

        # Second run should be budget-exhausted
        engine2 = self._make_engine(state)
        result = engine2.run()
        assert result is None

    def test_does_not_re_quote_same_post(self, state):
        engine = self._make_engine(state)
        engine.run()

        # Same post should be skipped (already quoted)
        engine2 = self._make_engine(state)
        engine2.max_quotes_per_day = 5  # allow more quotes
        result = engine2.run()
        assert result is None
