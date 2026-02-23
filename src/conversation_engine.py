"""Conversation continuation — follow up on replies to build real conversations."""

import logging
from datetime import datetime, timedelta, timezone

from src.gemini_client import GeminiClient
from src.state import StateManager
from src.threads_client import ThreadsAPIError, ThreadsClient

logger = logging.getLogger(__name__)


class ConversationEngine:
    def __init__(
        self,
        threads: ThreadsClient,
        gemini: GeminiClient,
        state: StateManager,
        max_followups_per_day: int = 3,
        lookback_hours: int = 48,
        dry_run: bool = False,
    ):
        self.threads = threads
        self.gemini = gemini
        self.state = state
        self.max_followups_per_day = max_followups_per_day
        self.lookback_hours = lookback_hours
        self.dry_run = dry_run

    def run(self) -> int:
        """Find conversations to continue and post follow-ups.

        Returns number of follow-ups posted.
        """
        tracker = self.state.load_conversation_tracker()
        if tracker.conversations_today >= self.max_followups_per_day:
            logger.info(
                "Conversation budget exhausted (%d/%d today)",
                tracker.conversations_today,
                self.max_followups_per_day,
            )
            return 0

        remaining = self.max_followups_per_day - tracker.conversations_today

        # Find our recent replies that might have responses
        cutoff = datetime.now(timezone.utc) - timedelta(hours=self.lookback_hours)
        history = self.state.load_posting_history()

        our_replies = []
        for record in history:
            if record.type != "ai_reply" or record.status != "posted":
                continue
            if not record.threads_post_id or not record.reply_to_id:
                continue
            if record.threads_post_id in tracker.replied_to_threads:
                continue
            if record.created_at:
                try:
                    ts = datetime.fromisoformat(record.created_at)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts < cutoff:
                        continue
                except ValueError:
                    continue
            our_replies.append(record)

        if not our_replies:
            logger.info("No recent replies to follow up on")
            return 0

        followups_posted = 0

        for record in our_replies:
            if followups_posted >= remaining:
                break

            # Fetch replies to the original post to find the conversation
            replies = self.threads.get_post_replies(record.reply_to_id)
            if not replies:
                continue

            # Look for replies that came AFTER our reply (responses to our comment)
            our_reply_id = record.threads_post_id

            # Also check replies to our reply directly
            our_replies_responses = self.threads.get_post_replies(our_reply_id)

            if not our_replies_responses:
                continue

            # Build conversation context
            context = [
                {
                    "username": record.reply_to_username,
                    "text": self._find_text_in_replies(replies, record.reply_to_id)
                    or "...",
                },
                {"username": "us", "text": record.content},
            ]

            # Add their response (most recent one)
            response = our_replies_responses[0]
            context.append(
                {
                    "username": response.get("username", "them"),
                    "text": response.get("text", ""),
                }
            )

            # Generate follow-up
            followup_text = self.gemini.generate_followup(context)
            if not followup_text:
                logger.info("Skipping follow-up — model returned SKIP or None")
                continue

            if self.dry_run:
                logger.info(
                    "[DRY RUN] Would follow up in conversation %s: %s",
                    our_reply_id,
                    followup_text,
                )
            else:
                try:
                    reply_to = response.get("id", our_reply_id)
                    self.threads.reply(reply_to, followup_text)
                except ThreadsAPIError as e:
                    logger.error("Failed to post follow-up: %s", e)
                    continue

            self.state.record_conversation_followup(our_reply_id)
            followups_posted += 1
            logger.info("Posted follow-up in conversation %s", our_reply_id)

        logger.info("Posted %d conversation follow-ups", followups_posted)
        return followups_posted

    def _find_text_in_replies(self, replies: list[dict], post_id: str) -> str | None:
        """Find the text of a specific post in a list of replies."""
        for reply in replies:
            if reply.get("id") == post_id:
                return reply.get("text", "")
        return None
