"""AI post generation — prompt-based and commit-based original content."""

import logging
import uuid
from datetime import datetime, timezone

from src.commit_miner import CommitMiner
from src.duplication_checker import DuplicationChecker
from src.gemini_client import GeminiClient
from src.review_queue import ReviewQueue
from src.state import PostingRecord, StateManager

logger = logging.getLogger(__name__)


class PostGenerator:
    def __init__(
        self,
        gemini: GeminiClient,
        state: StateManager,
        dedup: DuplicationChecker,
        review_queue: ReviewQueue,
        commit_miner: CommitMiner | None = None,
        dry_run: bool = False,
        run_id: str = "",
    ):
        self.gemini = gemini
        self.state = state
        self.dedup = dedup
        self.review_queue = review_queue
        self.commit_miner = commit_miner
        self.dry_run = dry_run
        self.run_id = run_id

    def generate(self) -> PostingRecord | None:
        """Generate an AI original post and queue it for review.

        Tries commit-based first (if enabled), then falls back to prompt-based.
        Returns the pending review record, or None if generation failed.
        """
        recent_posts = self.state.get_recent_posts(days=30)
        recent_texts = [r.content for r in recent_posts if r.content]

        post_text = None
        source = ""

        # Mode 1: Commit-based
        if self.commit_miner:
            highlights = self.commit_miner.mine()
            if highlights:
                post_text = self.gemini.summarize_commits(highlights)
                source = "commit_miner"
                logger.info("Generated commit-based post")

        # Mode 2: Prompt-based fallback
        if not post_text:
            post_text = self.gemini.generate_post(
                prompt=(
                    "Share an insight, tip, or behind-the-scenes "
                    "update about building your product"
                ),
                recent_post_texts=recent_texts,
            )
            source = "prompt"
            logger.info("Generated prompt-based post")

        if not post_text:
            logger.warning("AI post generation returned nothing")
            return None

        # Dedup check
        is_dup, reason = self.dedup.is_duplicate(post_text, recent_posts)
        if is_dup:
            logger.info("Generated post is duplicate: %s", reason)
            return None

        # Create record
        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="ai_original",
            status="pending_review",
            content=post_text,
            source=source,
            created_at=datetime.now(timezone.utc).isoformat(),
            run_id=self.run_id,
        )

        # Queue for review via GitHub Issues
        if self.dry_run:
            logger.info("[DRY RUN] Would create review issue for: %s", post_text[:80])
        else:
            issue_number = self.review_queue.create_issue(record)
            if issue_number:
                record.github_issue_number = issue_number

        self.state.add_posting_record(record)
        return record
