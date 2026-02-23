"""Schedule reader — parses content/schedule.md and tracks posting cursor."""

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from src.state import ScheduleCursor, StateManager

logger = logging.getLogger(__name__)


@dataclass
class ScheduledPost:
    index: int
    stream: str
    content: str
    chain: list[str] = None

    def __post_init__(self):
        if self.chain is None:
            self.chain = []

    @property
    def is_chain(self) -> bool:
        return len(self.chain) > 1


class ContentManager:
    def __init__(self, schedule_file: Path, state: StateManager):
        self.schedule_file = schedule_file
        self.state = state
        self._posts: list[ScheduledPost] | None = None

    def _compute_hash(self) -> str:
        if not self.schedule_file.exists():
            return ""
        content = self.schedule_file.read_text()
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def _parse_schedule(self) -> list[ScheduledPost]:
        """Parse schedule.md into individual posts.

        Format:
            ## Stream: Name
            Post content here...
            ---
            Another post...
            ---
            ## Stream: Other Name
            Post in other stream...
        """
        if not self.schedule_file.exists():
            logger.warning("Schedule file not found: %s", self.schedule_file)
            return []

        text = self.schedule_file.read_text()
        posts = []
        current_stream = "General"
        index = 0

        # Split by stream headers first
        sections = re.split(r"^## Stream:\s*(.+)$", text, flags=re.MULTILINE)

        # sections[0] = content before first header (if any)
        # sections[1] = first stream name, sections[2] = content, etc.

        # Handle content before any stream header
        parts = [(current_stream, sections[0])] if sections[0].strip() else []

        # Pair up stream names with their content
        for i in range(1, len(sections), 2):
            if i + 1 < len(sections):
                parts.append((sections[i].strip(), sections[i + 1]))

        for stream, content in parts:
            # Split content by --- separators
            raw_posts = re.split(r"^---+$", content, flags=re.MULTILINE)

            for raw in raw_posts:
                cleaned = raw.strip()
                # Skip empty sections and comments
                if not cleaned:
                    continue
                # Skip lines that are all comments
                lines = [
                    line
                    for line in cleaned.split("\n")
                    if line.strip() and not line.strip().startswith("<!--")
                ]
                if not lines:
                    continue

                # Check for chain separator (===)
                chain_parts = re.split(r"^===+$", cleaned, flags=re.MULTILINE)
                chain_parts = [p.strip() for p in chain_parts if p.strip()]

                if len(chain_parts) > 1:
                    posts.append(
                        ScheduledPost(
                            index=index,
                            stream=stream,
                            content=chain_parts[0],
                            chain=chain_parts,
                        )
                    )
                else:
                    posts.append(
                        ScheduledPost(index=index, stream=stream, content=cleaned)
                    )
                index += 1

        return posts

    @property
    def posts(self) -> list[ScheduledPost]:
        if self._posts is None:
            self._posts = self._parse_schedule()
        return self._posts

    def next_scheduled_post(
        self, day_of_week: str | None = None, pillar_schedule: dict | None = None
    ) -> ScheduledPost | None:
        """Return the next unposted scheduled post, or None if exhausted.

        If pillar_schedule is provided and day_of_week is set, filters posts
        by the stream(s) assigned to today. Falls back to linear order if
        no pillar posts remain for today.
        """
        cursor = self.state.load_schedule_cursor()
        current_hash = self._compute_hash()

        # Detect schedule edits
        if cursor.schedule_hash and cursor.schedule_hash != current_hash:
            logger.warning(
                "Schedule file has been modified since last run "
                "(hash %s -> %s). Continuing from cursor position %d.",
                cursor.schedule_hash,
                current_hash,
                cursor.last_posted_index,
            )

        next_index = cursor.last_posted_index + 1
        if next_index >= len(self.posts):
            logger.info("Schedule exhausted (%d posts total)", len(self.posts))
            return None

        # If pillar schedule is configured, try to find a post matching today's pillars
        if pillar_schedule and day_of_week:
            todays_pillars = pillar_schedule.get(day_of_week, [])
            if todays_pillars:
                for post in self.posts[next_index:]:
                    if post.stream in todays_pillars:
                        return post
                logger.info(
                    "No %s posts remaining for %s, falling back to linear order",
                    todays_pillars,
                    day_of_week,
                )

        return self.posts[next_index]

    def mark_posted(self, post: ScheduledPost) -> None:
        """Advance the cursor past the given post."""
        cursor = ScheduleCursor(
            last_posted_index=post.index,
            schedule_hash=self._compute_hash(),
        )
        self.state.save_schedule_cursor(cursor)
        logger.info(
            "Marked post %d (%s) as posted, cursor advanced",
            post.index,
            post.stream,
        )

    def remaining_posts_by_pillar(self) -> dict[str, int]:
        """Count unposted posts per stream from cursor position onward."""
        cursor = self.state.load_schedule_cursor()
        next_index = cursor.last_posted_index + 1
        counts: dict[str, int] = {}
        for post in self.posts[next_index:]:
            counts[post.stream] = counts.get(post.stream, 0) + 1
        return counts

    def get_pillar_posts(self, pillar: str) -> list[str]:
        """Return all post texts for a given pillar (for dedup context)."""
        return [post.content for post in self.posts if post.stream == pillar]

    def total_posts(self) -> int:
        return len(self.posts)

    def remaining_posts(self) -> int:
        cursor = self.state.load_schedule_cursor()
        return max(0, len(self.posts) - (cursor.last_posted_index + 1))
