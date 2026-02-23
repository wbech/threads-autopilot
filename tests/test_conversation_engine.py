"""Tests for conversation_engine.py."""

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

from src.conversation_engine import ConversationEngine
from src.state import PostingRecord


class TestConversationEngine:
    def _make_engine(self, state, dry_run=False):
        threads = MagicMock()
        threads.user_id = "own_123"
        threads.get_post_replies.return_value = []
        threads.reply.return_value = "followup_media_id"

        gemini = MagicMock()
        gemini.generate_followup.return_value = "Great point, totally agree!"

        return ConversationEngine(
            threads=threads,
            gemini=gemini,
            state=state,
            max_followups_per_day=3,
            lookback_hours=48,
            dry_run=dry_run,
        )

    def _add_reply_record(self, state, reply_id="reply_1", reply_to_id="post_1"):
        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="ai_reply",
            status="posted",
            content="That's a great insight!",
            threads_post_id=reply_id,
            reply_to_id=reply_to_id,
            reply_to_username="someone",
            source="reply:training plan",
            created_at=datetime.now(timezone.utc).isoformat(),
            run_id="test",
        )
        state.add_posting_record(record)
        return record

    def test_no_recent_replies_returns_zero(self, state):
        engine = self._make_engine(state)
        result = engine.run()
        assert result == 0

    def test_budget_exhausted_returns_zero(self, state):
        self._add_reply_record(state)
        engine = self._make_engine(state)

        # Exhaust budget
        tracker = state.load_conversation_tracker()
        tracker.conversations_today = 3
        state.save_conversation_tracker(tracker)

        result = engine.run()
        assert result == 0

    def test_posts_followup_when_response_exists(self, state):
        self._add_reply_record(state)
        engine = self._make_engine(state)

        # Mock: our reply got a response
        engine.threads.get_post_replies.side_effect = [
            [{"id": "post_1", "text": "Original post", "username": "someone"}],
            [{"id": "response_1", "text": "Thanks for the reply!", "username": "them"}],
        ]

        result = engine.run()
        assert result == 1
        engine.threads.reply.assert_called_once()

    def test_dry_run_does_not_post(self, state):
        self._add_reply_record(state)
        engine = self._make_engine(state, dry_run=True)

        engine.threads.get_post_replies.side_effect = [
            [{"id": "post_1", "text": "Original", "username": "someone"}],
            [{"id": "resp_1", "text": "Thanks!", "username": "them"}],
        ]

        result = engine.run()
        assert result == 1
        engine.threads.reply.assert_not_called()

    def test_skips_when_gemini_returns_none(self, state):
        self._add_reply_record(state)
        engine = self._make_engine(state)
        engine.gemini.generate_followup.return_value = None

        engine.threads.get_post_replies.side_effect = [
            [{"id": "post_1", "text": "Original", "username": "someone"}],
            [{"id": "resp_1", "text": "Thanks!", "username": "them"}],
        ]

        result = engine.run()
        assert result == 0

    def test_does_not_revisit_same_thread(self, state):
        self._add_reply_record(state, reply_id="reply_1")
        engine = self._make_engine(state)

        # Mark as already followed up
        state.record_conversation_followup("reply_1")

        engine.threads.get_post_replies.return_value = [
            {"id": "resp", "text": "Thanks!", "username": "them"}
        ]

        result = engine.run()
        assert result == 0
