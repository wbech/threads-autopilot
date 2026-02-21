"""Tests for post_generator.py."""

from unittest.mock import MagicMock

from src.duplication_checker import DuplicationChecker
from src.post_generator import PostGenerator
from src.review_queue import ReviewQueue


class TestPostGenerator:
    def _make_generator(
        self, state, post_text="Great new post!", dry_run=False, commit_highlights=None
    ):
        gemini = MagicMock()
        gemini.generate_post.return_value = post_text
        gemini.summarize_commits.return_value = (
            "Shipped a cool feature this week!" if commit_highlights else None
        )

        dedup = DuplicationChecker(threshold=0.85)
        review_queue = MagicMock(spec=ReviewQueue)
        review_queue.create_issue.return_value = 42

        commit_miner = None
        if commit_highlights is not None:
            commit_miner = MagicMock()
            commit_miner.mine.return_value = commit_highlights

        return PostGenerator(
            gemini=gemini,
            state=state,
            dedup=dedup,
            review_queue=review_queue,
            commit_miner=commit_miner,
            dry_run=dry_run,
            run_id="test-run",
        )

    def test_generates_prompt_based_post(self, state):
        gen = self._make_generator(state)
        record = gen.generate()

        assert record is not None
        assert record.type == "ai_original"
        assert record.status == "pending_review"
        assert record.source == "prompt"
        assert record.github_issue_number == 42

    def test_prefers_commit_based_when_available(self, state):
        gen = self._make_generator(
            state, commit_highlights=["Added plan pause feature", "Fixed date bug"]
        )
        record = gen.generate()

        assert record is not None
        assert record.source == "commit_miner"

    def test_falls_back_to_prompt_when_no_commits(self, state):
        gen = self._make_generator(state, commit_highlights=[])
        record = gen.generate()

        assert record is not None
        assert record.source == "prompt"

    def test_returns_none_when_generation_fails(self, state):
        gen = self._make_generator(state, post_text=None)
        gen.gemini.generate_post.return_value = None
        record = gen.generate()
        assert record is None

    def test_dry_run_skips_issue_creation(self, state):
        gen = self._make_generator(state, dry_run=True)
        record = gen.generate()

        assert record is not None
        gen.review_queue.create_issue.assert_not_called()

    def test_saves_record_to_state(self, state):
        gen = self._make_generator(state)
        gen.generate()

        history = state.load_posting_history()
        assert len(history) == 1
        assert history[0].type == "ai_original"
