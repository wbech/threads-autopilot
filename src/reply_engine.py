"""Reply pipeline — search, filter, generate, post replies."""

import logging
import uuid
from datetime import datetime, timezone

from src.bot_filter import BotFilter
from src.duplication_checker import DuplicationChecker
from src.gemini_client import GeminiClient
from src.state import PostingRecord, StateManager
from src.threads_client import ThreadsAPIError, ThreadsClient

logger = logging.getLogger(__name__)


class ReplyEngine:
    def __init__(
        self,
        threads: ThreadsClient,
        gemini: GeminiClient,
        state: StateManager,
        dedup: DuplicationChecker,
        keywords: list[str],
        max_replies_per_run: int = 5,
        max_replies_per_day: int = 10,
        min_follower_count: int = 100,
        min_post_count: int = 10,
        dry_run: bool = False,
        run_id: str = "",
    ):
        self.threads = threads
        self.gemini = gemini
        self.state = state
        self.dedup = dedup
        self.keywords = keywords
        self.max_replies_per_run = max_replies_per_run
        self.max_replies_per_day = max_replies_per_day
        self.min_follower_count = min_follower_count
        self.min_post_count = min_post_count
        self.dry_run = dry_run
        self.run_id = run_id

    def run(self) -> list[PostingRecord]:
        """Execute the full reply pipeline. Returns list of posted replies."""
        # 1. Check daily budget
        reply_targets = self.state.load_reply_targets()
        remaining_budget = self.max_replies_per_day - reply_targets.total_replies_today

        if remaining_budget <= 0:
            logger.info(
                "Daily reply budget exhausted (%d today)",
                reply_targets.total_replies_today,
            )
            return []

        run_limit = min(self.max_replies_per_run, remaining_budget)
        logger.info(
            "Reply budget: %d remaining today, %d this run",
            remaining_budget,
            run_limit,
        )

        # 2. Pick keyword (rotate through list)
        if not self.keywords:
            logger.warning("No reply keywords configured")
            return []

        keyword_index = reply_targets.total_replies_today % len(self.keywords)
        keyword = self.keywords[keyword_index]
        logger.info("Searching for keyword: %s", keyword)

        # 3. Search for candidates
        try:
            candidates = self.threads.search(keyword)
        except ThreadsAPIError as e:
            logger.error("Search failed: %s", e)
            return []

        if not candidates:
            logger.info("No search results for '%s'", keyword)
            return []

        logger.info("Found %d candidates for '%s'", len(candidates), keyword)

        # 4. Bot filter
        bot_filter = BotFilter(
            threads_client=self.threads,
            own_user_id=self.threads.user_id,
            min_follower_count=self.min_follower_count,
            min_post_count=self.min_post_count,
            already_replied_to=reply_targets.users_replied_to,
        )
        filtered = bot_filter.filter(candidates)

        if not filtered:
            logger.info("No candidates passed bot filter")
            return []

        # 5. Limit to run budget
        targets = filtered[:run_limit]

        # 6. Generate and post replies
        recent_posts = self.state.get_recent_posts(days=30)
        posted_replies = []

        for target in targets:
            target_id = target.get("id", "")
            target_username = target.get("username", "unknown")
            target_text = target.get("text", "")

            # Generate reply
            reply_text = self.gemini.generate_reply(target)
            if not reply_text:
                logger.info("Skipped reply to @%s", target_username)
                continue

            # Dedup check
            is_dup, reason = self.dedup.is_duplicate(reply_text, recent_posts)
            if is_dup:
                logger.info("Reply to @%s is duplicate: %s", target_username, reason)
                continue

            # Post reply
            record = PostingRecord(
                id=str(uuid.uuid4()),
                type="ai_reply",
                status="posted",
                content=reply_text,
                reply_to_id=target_id,
                reply_to_username=target_username,
                source=f"reply:{keyword}",
                created_at=datetime.now(timezone.utc).isoformat(),
                run_id=self.run_id,
            )

            if self.dry_run:
                logger.info(
                    "[DRY RUN] Would reply to @%s (%s): %s",
                    target_username,
                    target_text[:50],
                    reply_text,
                )
                record.status = "dry_run"
            else:
                try:
                    media_id = self.threads.reply(target_id, reply_text)
                    record.threads_post_id = media_id
                    logger.info("Replied to @%s: %s", target_username, reply_text[:80])
                except ThreadsAPIError as e:
                    logger.error("Failed to post reply to @%s: %s", target_username, e)
                    continue

            # Record
            self.state.add_posting_record(record)
            self.state.record_reply(target_username)
            posted_replies.append(record)

        logger.info("Posted %d replies this run", len(posted_replies))
        return posted_replies
