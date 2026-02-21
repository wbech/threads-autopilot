"""Tests for reply_engine.py."""

from unittest.mock import MagicMock

from src.duplication_checker import DuplicationChecker
from src.reply_engine import ReplyEngine


class TestReplyEngine:
    def _make_engine(
        self, state, search_results=None, reply_text="Nice insight!", **kwargs
    ):
        threads = MagicMock()
        threads.user_id = "own_123"
        threads.search.return_value = search_results or []
        threads.reply.return_value = "media_789"

        # Profile for bot filter
        threads.get_user_profile.return_value = {
            "followers_count": 500,
            "threads_count": 50,
            "threads_biography": "Creator and builder",
        }

        gemini = MagicMock()
        gemini.generate_reply.return_value = reply_text

        dedup = DuplicationChecker(threshold=0.85)

        return ReplyEngine(
            threads=threads,
            gemini=gemini,
            state=state,
            dedup=dedup,
            keywords=["productivity tips", "creative work"],
            max_replies_per_run=kwargs.get("max_replies_per_run", 5),
            max_replies_per_day=kwargs.get("max_replies_per_day", 10),
            dry_run=kwargs.get("dry_run", False),
            run_id="test-run",
        )

    def test_no_keywords_returns_empty(self, state):
        engine = self._make_engine(state)
        engine.keywords = []
        result = engine.run()
        assert result == []

    def test_no_search_results_returns_empty(self, state):
        engine = self._make_engine(state, search_results=[])
        result = engine.run()
        assert result == []

    def test_posts_reply_to_quality_candidate(self, state):
        candidates = [
            {
                "id": "post_1",
                "username": "testuser42",
                "user_id": "user_42",
                "text": "Just launched my first project!",
            }
        ]
        engine = self._make_engine(state, search_results=candidates)
        result = engine.run()

        assert len(result) == 1
        assert result[0].type == "ai_reply"
        assert result[0].status == "posted"
        assert result[0].reply_to_username == "testuser42"

    def test_dry_run_does_not_post(self, state):
        candidates = [
            {
                "id": "post_1",
                "username": "testuser42",
                "user_id": "user_42",
                "text": "Any productivity tips?",
            }
        ]
        engine = self._make_engine(state, search_results=candidates, dry_run=True)
        result = engine.run()

        assert len(result) == 1
        assert result[0].status == "dry_run"
        engine.threads.reply.assert_not_called()

    def test_respects_daily_budget(self, state):
        # Set today's replies to max
        targets = state.load_reply_targets()
        targets.total_replies_today = 10
        state.save_reply_targets(targets)

        engine = self._make_engine(state, max_replies_per_day=10)
        result = engine.run()
        assert result == []

    def test_skips_when_gemini_returns_none(self, state):
        candidates = [
            {
                "id": "post_1",
                "username": "testuser42",
                "user_id": "user_42",
                "text": "Random post",
            }
        ]
        engine = self._make_engine(state, search_results=candidates, reply_text=None)
        engine.gemini.generate_reply.return_value = None
        result = engine.run()
        assert result == []

    def test_records_reply_in_state(self, state):
        candidates = [
            {
                "id": "post_1",
                "username": "testuser42",
                "user_id": "user_42",
                "text": "Quick question for everyone",
            }
        ]
        engine = self._make_engine(state, search_results=candidates)
        engine.run()

        targets = state.load_reply_targets()
        assert "testuser42" in targets.users_replied_to
        assert targets.total_replies_today == 1
