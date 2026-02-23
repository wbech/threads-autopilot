"""Tests for keyword_discovery.py."""

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

from src.keyword_discovery import KeywordDiscovery
from src.state import EngagementRecord, PostingRecord


class TestKeywordDiscovery:
    def _make_discovery(self, state):
        threads = MagicMock()
        threads.search.return_value = [{"id": f"result_{i}"} for i in range(5)]

        gemini = MagicMock()
        gemini.extract_topic_keywords.return_value = [
            "running recovery",
            "training load",
            "injury prevention",
        ]

        return KeywordDiscovery(
            threads=threads,
            gemini=gemini,
            state=state,
            max_candidates=5,
        )

    def _seed_data(self, state):
        """Add engagement stats and posting history for discovery to work with."""
        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="scheduled",
            status="posted",
            content="Rest days are when your body gets stronger.",
            threads_post_id="top_post_1",
            source="schedule:0",
            created_at=datetime.now(timezone.utc).isoformat(),
            run_id="test",
        )
        state.add_posting_record(record)

        state.save_engagement_stats(
            [
                EngagementRecord(
                    threads_post_id="top_post_1",
                    post_type="scheduled",
                    source="schedule:0",
                    likes=25,
                    replies=8,
                    reposts=3,
                )
            ]
        )

    def test_discovers_keywords_from_top_posts(self, state):
        self._seed_data(state)
        discovery = self._make_discovery(state)
        results = discovery.discover()

        assert len(results) > 0
        assert all("keyword" in r for r in results)
        assert all("result_count" in r for r in results)

    def test_returns_empty_without_engagement_data(self, state):
        discovery = self._make_discovery(state)
        results = discovery.discover()
        assert results == []

    def test_respects_max_candidates(self, state):
        self._seed_data(state)
        discovery = self._make_discovery(state)
        discovery.max_candidates = 2

        results = discovery.discover()
        assert len(results) <= 2

    def test_filters_low_result_keywords(self, state):
        self._seed_data(state)
        discovery = self._make_discovery(state)
        # Return only 1 result per search (below threshold of 3)
        discovery.threads.search.return_value = [{"id": "only_one"}]

        results = discovery.discover()
        assert results == []

    def test_handles_gemini_failure(self, state):
        self._seed_data(state)
        discovery = self._make_discovery(state)
        discovery.gemini.extract_topic_keywords.return_value = []

        results = discovery.discover()
        assert results == []
