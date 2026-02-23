"""Tests for engagement_tracker.py."""

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

from src.engagement_tracker import EngagementTracker
from src.state import EngagementRecord, PostingRecord


class TestEngagementCollection:
    def _make_tracker(self, state):
        threads = MagicMock()
        threads.get_post_insights.return_value = {
            "views": 100,
            "likes": 10,
            "replies": 3,
            "reposts": 1,
        }
        threads.get_post_replies.return_value = [
            {"username": "fan1", "text": "Great post!"},
            {"username": "fan2", "text": "Love this"},
        ]
        return EngagementTracker(threads, state)

    def _add_posted_record(self, state, post_id="post_1", source="schedule:0"):
        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="scheduled",
            status="posted",
            content="Test post",
            threads_post_id=post_id,
            source=source,
            created_at=datetime.now(timezone.utc).isoformat(),
            run_id="test",
        )
        state.add_posting_record(record)
        return record

    def test_collects_engagement_for_new_posts(self, state):
        self._add_posted_record(state)
        tracker = self._make_tracker(state)
        count = tracker.collect()
        assert count == 1

        stats = state.load_engagement_stats()
        assert len(stats) == 1
        assert stats[0].views == 100
        assert stats[0].likes == 10

    def test_skips_already_tracked_posts(self, state):
        self._add_posted_record(state)
        tracker = self._make_tracker(state)

        tracker.collect()
        count = tracker.collect()  # second call
        assert count == 0

    def test_tracks_champions_from_replies(self, state):
        self._add_posted_record(state)
        tracker = self._make_tracker(state)
        tracker.collect()

        champions = state.load_champions()
        assert "fan1" in champions
        assert "fan2" in champions
        assert champions["fan1"]["interactions"] == 1

    def test_champion_interactions_accumulate(self, state):
        self._add_posted_record(state, post_id="post_1")
        self._add_posted_record(state, post_id="post_2")

        tracker = self._make_tracker(state)
        tracker.collect()

        champions = state.load_champions()
        assert champions["fan1"]["interactions"] == 2


class TestKeywordScores:
    def test_computes_keyword_averages(self, state):
        state.save_engagement_stats(
            [
                EngagementRecord(
                    threads_post_id="p1",
                    post_type="ai_reply",
                    source="reply:training plan",
                    likes=10,
                    replies=2,
                    reposts=1,
                ),
                EngagementRecord(
                    threads_post_id="p2",
                    post_type="ai_reply",
                    source="reply:training plan",
                    likes=4,
                    replies=0,
                    reposts=0,
                ),
                EngagementRecord(
                    threads_post_id="p3",
                    post_type="ai_reply",
                    source="reply:easy pace",
                    likes=20,
                    replies=5,
                    reposts=3,
                ),
            ]
        )
        threads = MagicMock()
        tracker = EngagementTracker(threads, state)
        scores = tracker.get_keyword_scores()

        assert "training plan" in scores
        assert "easy pace" in scores
        # training plan: (10 + 2*3 + 1*2 + 4 + 0 + 0) / 2 = 11.0
        assert scores["training plan"] == 11.0

    def test_empty_stats_returns_empty(self, state):
        threads = MagicMock()
        tracker = EngagementTracker(threads, state)
        assert tracker.get_keyword_scores() == {}


class TestTimingStats:
    def test_groups_by_hour_and_day(self, state):
        state.save_engagement_stats(
            [
                EngagementRecord(
                    threads_post_id="p1",
                    post_type="scheduled",
                    source="schedule:0",
                    likes=10,
                    replies=0,
                    reposts=0,
                    hour_of_day=14,
                    day_of_week="Monday",
                ),
                EngagementRecord(
                    threads_post_id="p2",
                    post_type="scheduled",
                    source="schedule:1",
                    likes=5,
                    replies=0,
                    reposts=0,
                    hour_of_day=14,
                    day_of_week="Wednesday",
                ),
            ]
        )
        threads = MagicMock()
        tracker = EngagementTracker(threads, state)
        timing = tracker.get_timing_stats()

        assert "14" in timing["by_hour"]
        assert "Monday" in timing["by_day"]
        assert timing["by_hour"]["14"] == 7.5  # avg of 10 and 5
