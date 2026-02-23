"""Quote post pipeline — find and quote high-quality posts with commentary."""

import logging
import uuid
from datetime import datetime, timezone

from src.duplication_checker import DuplicationChecker
from src.gemini_client import GeminiClient
from src.state import PostingRecord, StateManager
from src.threads_client import ThreadsAPIError, ThreadsClient

logger = logging.getLogger(__name__)


class QuoteEngine:
    def __init__(
        self,
        threads: ThreadsClient,
        gemini: GeminiClient,
        state: StateManager,
        dedup: DuplicationChecker,
        keywords: list[str],
        max_quotes_per_day: int = 1,
        min_likes_to_quote: int = 5,
        dry_run: bool = False,
        run_id: str = "",
    ):
        self.threads = threads
        self.gemini = gemini
        self.state = state
        self.dedup = dedup
        self.keywords = keywords
        self.max_quotes_per_day = max_quotes_per_day
        self.min_likes_to_quote = min_likes_to_quote
        self.dry_run = dry_run
        self.run_id = run_id

    def run(self) -> PostingRecord | None:
        """Execute the quote post pipeline. Returns posted record or None."""
        # Check daily budget
        todays_quotes = self._get_todays_quote_count()
        if todays_quotes >= self.max_quotes_per_day:
            logger.info(
                "Quote budget exhausted (%d/%d today)",
                todays_quotes,
                self.max_quotes_per_day,
            )
            return None

        # Get already-quoted post IDs to avoid re-quoting
        quoted_ids = self._get_quoted_post_ids()

        # Search for quotable posts
        for keyword in self.keywords:
            candidates = []
            try:
                results = self.threads.search(keyword)
            except ThreadsAPIError as e:
                logger.debug("Quote search failed for '%s': %s", keyword, e)
                continue

            for post in results:
                post_id = post.get("id", "")
                if not post_id or post_id in quoted_ids:
                    continue

                # Skip own posts
                username = post.get("username", "")
                if not username:
                    continue

                candidates.append(post)

            if not candidates:
                continue

            # Filter by engagement (check insights)
            for candidate in candidates:
                metrics = self.threads.get_post_insights(candidate["id"])
                likes = metrics.get("likes", 0)
                if likes < self.min_likes_to_quote:
                    continue

                # Generate commentary
                commentary = self.gemini.generate_quote_commentary(candidate)
                if not commentary:
                    continue

                # Dedup check
                recent = self.state.get_recent_posts(days=30)
                is_dup, reason = self.dedup.is_duplicate(commentary, recent)
                if is_dup:
                    logger.info("Quote commentary is duplicate: %s", reason)
                    continue

                # Post quote
                record = PostingRecord(
                    id=str(uuid.uuid4()),
                    type="quote",
                    status="posted",
                    content=commentary,
                    reply_to_id=candidate["id"],
                    reply_to_username=candidate.get("username", ""),
                    source=f"quote:{keyword}",
                    created_at=datetime.now(timezone.utc).isoformat(),
                    run_id=self.run_id,
                )

                if self.dry_run:
                    logger.info(
                        "[DRY RUN] Would quote @%s: %s",
                        candidate.get("username"),
                        commentary[:80],
                    )
                    record.status = "dry_run"
                else:
                    try:
                        media_id = self.threads.quote_post(candidate["id"], commentary)
                        record.threads_post_id = media_id
                    except ThreadsAPIError as e:
                        logger.error("Failed to post quote: %s", e)
                        continue

                self.state.add_posting_record(record)
                logger.info("Posted quote of @%s", candidate.get("username"))
                return record

        logger.info("No suitable posts found to quote")
        return None

    def _get_todays_quote_count(self) -> int:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        history = self.state.load_posting_history()
        return sum(
            1
            for r in history
            if r.type == "quote"
            and r.status == "posted"
            and r.created_at.startswith(today)
        )

    def _get_quoted_post_ids(self) -> set[str]:
        history = self.state.load_posting_history()
        return {r.reply_to_id for r in history if r.type == "quote" and r.reply_to_id}
