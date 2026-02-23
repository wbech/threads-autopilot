"""Engagement data collection, champion tracking, and timing analysis."""

import logging
from datetime import datetime, timedelta, timezone

from src.state import EngagementRecord, StateManager
from src.threads_client import ThreadsClient

logger = logging.getLogger(__name__)


class EngagementTracker:
    def __init__(self, threads: ThreadsClient, state: StateManager):
        self.threads = threads
        self.state = state

    def collect(self) -> int:
        """Collect engagement data for recent posts that haven't been tracked yet.

        Returns the number of new records collected.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        history = self.state.load_posting_history()
        tracked_ids = self.state.get_tracked_post_ids()

        collected = 0
        for record in history:
            if record.status != "posted":
                continue
            if not record.threads_post_id:
                continue
            if record.threads_post_id in tracked_ids:
                continue

            # Only collect for posts within the last 7 days
            if record.created_at:
                try:
                    ts = datetime.fromisoformat(record.created_at)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts < cutoff:
                        continue
                except ValueError:
                    continue

            metrics = self.threads.get_post_insights(record.threads_post_id)
            if not metrics:
                continue

            # Parse time info from created_at
            hour_of_day = -1
            day_of_week = ""
            if record.created_at:
                try:
                    ts = datetime.fromisoformat(record.created_at)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    hour_of_day = ts.hour
                    day_of_week = ts.strftime("%A")
                except ValueError:
                    pass

            engagement = EngagementRecord(
                threads_post_id=record.threads_post_id,
                post_type=record.type,
                source=record.source,
                views=metrics.get("views", 0),
                likes=metrics.get("likes", 0),
                replies=metrics.get("replies", 0),
                reposts=metrics.get("reposts", 0),
                collected_at=datetime.now(timezone.utc).isoformat(),
                posted_at=record.created_at,
                hour_of_day=hour_of_day,
                day_of_week=day_of_week,
            )
            self.state.add_engagement_record(engagement)
            collected += 1

            # Track champions: fetch replies and record usernames
            self._track_champions(record.threads_post_id)

        if collected:
            logger.info("Collected engagement data for %d posts", collected)
        return collected

    def _track_champions(self, media_id: str) -> None:
        """Fetch replies to a post and track the usernames as potential champions."""
        replies = self.threads.get_post_replies(media_id)
        for reply in replies:
            username = reply.get("username", "")
            if username:
                self.state.update_champion(username)

    def get_keyword_scores(self) -> dict[str, float]:
        """Compute weighted engagement score per keyword.

        Returns {keyword: average_engagement_score}.
        """
        stats = self.state.load_engagement_stats()
        keyword_totals: dict[str, list[float]] = {}

        for record in stats:
            if not record.source.startswith("reply:"):
                continue
            keyword = record.source.removeprefix("reply:")
            score = record.replies * 3 + record.reposts * 2 + record.likes
            keyword_totals.setdefault(keyword, []).append(score)

        return {
            kw: sum(scores) / len(scores)
            for kw, scores in keyword_totals.items()
            if scores
        }

    def get_content_type_scores(self) -> dict[str, float]:
        """Compute average engagement per content type."""
        stats = self.state.load_engagement_stats()
        type_totals: dict[str, list[float]] = {}

        for record in stats:
            score = record.replies * 3 + record.reposts * 2 + record.likes
            type_totals.setdefault(record.post_type, []).append(score)

        return {
            pt: sum(scores) / len(scores)
            for pt, scores in type_totals.items()
            if scores
        }

    def get_timing_stats(self) -> dict[str, dict[str, float]]:
        """Get engagement stats by hour-of-day and day-of-week.

        Returns {"by_hour": {hour: avg_score}, "by_day": {day: avg_score}}.
        """
        stats = self.state.load_engagement_stats()

        hour_totals: dict[int, list[float]] = {}
        day_totals: dict[str, list[float]] = {}

        for record in stats:
            score = record.replies * 3 + record.reposts * 2 + record.likes
            if record.hour_of_day >= 0:
                hour_totals.setdefault(record.hour_of_day, []).append(score)
            if record.day_of_week:
                day_totals.setdefault(record.day_of_week, []).append(score)

        by_hour = {
            str(h): sum(scores) / len(scores)
            for h, scores in sorted(hour_totals.items())
            if scores
        }
        by_day = {
            d: sum(scores) / len(scores) for d, scores in day_totals.items() if scores
        }
        return {"by_hour": by_hour, "by_day": by_day}
