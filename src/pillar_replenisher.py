"""Pillar replenishment — detects low pillars and generates fresh posts."""

import logging
from pathlib import Path

from src.config import ReplenishmentConfig
from src.content_manager import ContentManager
from src.duplication_checker import DuplicationChecker
from src.gemini_client import GeminiClient
from src.state import StateManager

logger = logging.getLogger(__name__)


class PillarReplenisher:
    def __init__(
        self,
        gemini: GeminiClient,
        state: StateManager,
        content_mgr: ContentManager,
        dedup: DuplicationChecker,
        config: ReplenishmentConfig,
        pillar_schedule: dict[str, list[str]],
    ):
        self.gemini = gemini
        self.state = state
        self.content_mgr = content_mgr
        self.dedup = dedup
        self.config = config
        self.pillar_schedule = pillar_schedule

    def _all_pillars(self) -> list[str]:
        """Get unique pillar names from the pillar schedule config."""
        pillars: list[str] = []
        for day_pillars in self.pillar_schedule.values():
            for p in day_pillars:
                if p not in pillars:
                    pillars.append(p)
        return pillars

    def detect_low_pillars(self) -> dict[str, int]:
        """Return pillars below the low threshold with their counts."""
        remaining = self.content_mgr.remaining_posts_by_pillar()
        low: dict[str, int] = {}
        for pillar in self._all_pillars():
            count = remaining.get(pillar, 0)
            if count < self.config.pillar_low_threshold:
                low[pillar] = count
        return low

    def load_seeds(self, seeds_file: Path) -> str:
        """Read the seeds file. Returns raw text or empty string."""
        if not seeds_file.exists():
            return ""
        text = seeds_file.read_text().strip()
        # Ignore if only a header remains
        lines = [
            line
            for line in text.split("\n")
            if line.strip() and not line.strip().startswith("#")
        ]
        return text if lines else ""

    def determine_target_pillars(
        self,
        seeds: str,
        explicit_pillars: list[str] | None = None,
    ) -> list[str]:
        """Decide which pillars to generate for.

        Priority:
        1. Explicit CLI pillars (always used if provided)
        2. Seed-matching pillars (if seeds exist)
        3. Low-threshold pillars (always included)
        """
        if explicit_pillars:
            return explicit_pillars

        all_pillars = self._all_pillars()
        targets: set[str] = set()

        # Always include low pillars
        low = self.detect_low_pillars()
        targets.update(low.keys())
        if low:
            logger.info("Low pillars: %s", low)

        # If seeds exist, classify and add matching pillars
        if seeds:
            matched = self.gemini.classify_seeds_by_pillar(seeds, all_pillars)
            if matched:
                logger.info("Seed-matching pillars: %s", matched)
                targets.update(matched)

        return sorted(targets)

    def generate_batch(self, pillar: str, count: int, seeds: str) -> list[str]:
        """Generate N posts for one pillar with angle rotation and dedup."""
        angles = self.state.get_least_used_angles(pillar, self.config.angles, count)
        existing_posts = self.content_mgr.get_pillar_posts(pillar)
        recent = self.state.get_recent_posts(days=30)
        recent_texts = [r.content for r in recent if r.content]

        generated: list[str] = []

        for i in range(count):
            angle = angles[i % len(angles)]
            post = None
            retries = 0

            while retries <= self.config.max_retries_per_post:
                candidate = self.gemini.generate_pillar_post(
                    pillar=pillar,
                    angle=angle,
                    existing_pillar_posts=existing_posts + generated,
                    recent_post_texts=recent_texts + generated,
                    seed_material=seeds,
                )
                if not candidate:
                    logger.warning(
                        "Gemini returned None for %s/%s (attempt %d)",
                        pillar,
                        angle,
                        retries + 1,
                    )
                    retries += 1
                    continue

                is_dup, reason = self.dedup.is_duplicate(candidate, recent)
                if is_dup:
                    logger.info(
                        "Generated post is duplicate: %s — retrying with new angle",
                        reason,
                    )
                    retries += 1
                    # Pick a different angle for retry
                    remaining_angles = [a for a in self.config.angles if a != angle]
                    if remaining_angles:
                        angle = remaining_angles[retries % len(remaining_angles)]
                    continue

                post = candidate
                break

            if post:
                generated.append(post)
                self.state.record_angle_usage(pillar, angle, post)
                logger.info(
                    "Generated %s post (%s): %s",
                    pillar,
                    angle,
                    post[:60],
                )
            else:
                logger.warning(
                    "Failed to generate non-duplicate post for %s after %d attempts",
                    pillar,
                    self.config.max_retries_per_post + 1,
                )

        return generated

    def replenish(
        self,
        seeds_file: Path,
        explicit_pillars: list[str] | None = None,
    ) -> dict[str, list[str]]:
        """Full replenishment pipeline.

        Returns dict mapping pillar name to list of generated post texts.
        """
        seeds = self.load_seeds(seeds_file)

        targets = self.determine_target_pillars(seeds, explicit_pillars)
        if not targets:
            logger.info("No pillars need replenishment")
            return {}

        logger.info("Replenishing pillars: %s", targets)
        results: dict[str, list[str]] = {}

        for pillar in targets:
            posts = self.generate_batch(pillar, self.config.batch_size, seeds)
            if posts:
                results[pillar] = posts

        total = sum(len(p) for p in results.values())
        logger.info("Generated %d posts across %d pillars", total, len(results))
        return results
