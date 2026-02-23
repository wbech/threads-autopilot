"""Keyword discovery — find new keywords based on top-performing content."""

import logging

from src.gemini_client import GeminiClient
from src.state import StateManager
from src.threads_client import ThreadsAPIError, ThreadsClient

logger = logging.getLogger(__name__)


class KeywordDiscovery:
    def __init__(
        self,
        threads: ThreadsClient,
        gemini: GeminiClient,
        state: StateManager,
        max_candidates: int = 5,
    ):
        self.threads = threads
        self.gemini = gemini
        self.state = state
        self.max_candidates = max_candidates

    def discover(self) -> list[dict]:
        """Discover new keyword candidates based on top-performing posts.

        Returns list of {keyword: str, result_count: int, reason: str}.
        """
        # Get top-performing posts from engagement stats
        stats = self.state.load_engagement_stats()
        if not stats:
            logger.info("No engagement data for keyword discovery")
            return []

        # Score and sort
        scored = []
        for record in stats:
            score = record.replies * 3 + record.reposts * 2 + record.likes
            scored.append((record, score))

        scored.sort(key=lambda x: x[1], reverse=True)

        # Get content of top posts from posting history
        history = self.state.load_posting_history()
        content_map = {r.threads_post_id: r.content for r in history}

        top_texts = []
        for record, score in scored[:10]:
            text = content_map.get(record.threads_post_id, "")
            if text:
                top_texts.append(text)

        if not top_texts:
            logger.info("No post content found for keyword extraction")
            return []

        # Extract topic keywords via Gemini
        candidate_phrases = self.gemini.extract_topic_keywords(top_texts)
        if not candidate_phrases:
            logger.info("No keyword candidates extracted")
            return []

        # Validate candidates by searching Threads
        validated = []
        for phrase in candidate_phrases[: self.max_candidates + 2]:
            try:
                results = self.threads.search(phrase, limit=10)
            except ThreadsAPIError:
                continue

            if len(results) >= 3:
                validated.append(
                    {
                        "keyword": phrase,
                        "result_count": len(results),
                        "reason": f"Found {len(results)} posts matching this term",
                    }
                )

        validated = validated[: self.max_candidates]

        if validated:
            logger.info(
                "Discovered %d keyword candidates: %s",
                len(validated),
                [v["keyword"] for v in validated],
            )

        return validated
