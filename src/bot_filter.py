"""Account quality filter — removes bots and low-quality accounts from reply targets."""

import logging

from src.threads_client import ThreadsAPIError, ThreadsClient

logger = logging.getLogger(__name__)


class BotFilter:
    def __init__(
        self,
        threads_client: ThreadsClient,
        own_user_id: str,
        min_follower_count: int = 100,
        min_post_count: int = 10,
        already_replied_to: list[str] | None = None,
    ):
        self.threads = threads_client
        self.own_user_id = own_user_id
        self.min_follower_count = min_follower_count
        self.min_post_count = min_post_count
        self.already_replied_to = set(already_replied_to or [])
        self._profile_cache: dict[str, dict] = {}

    def _get_profile(self, user_id: str) -> dict | None:
        """Fetch user profile with per-run caching."""
        if user_id in self._profile_cache:
            return self._profile_cache[user_id]

        try:
            profile = self.threads.get_user_profile(user_id)
            self._profile_cache[user_id] = profile
            return profile
        except ThreadsAPIError as e:
            logger.debug("Could not fetch profile for %s: %s", user_id, e)
            self._profile_cache[user_id] = {}
            return None

    def filter(self, candidates: list[dict]) -> list[dict]:
        """Filter a list of post candidates, returning only quality targets.

        Each candidate is a post dict with at least 'id', 'username', and optionally
        user metadata.

        Filter pipeline (cheapest checks first):
        1. Skip own posts
        2. Skip users already replied to today
        3. Follower count check
        4. Post count check
        5. Bio presence heuristic
        """
        passed = []

        for post in candidates:
            username = post.get("username", "")
            user_id = post.get("user_id", "")

            # 1. Skip own posts
            if user_id == self.own_user_id:
                logger.debug("Skipping own post")
                continue

            # 2. Skip users already replied to today
            if username in self.already_replied_to:
                logger.debug("Skipping @%s — already replied today", username)
                continue

            # 3-5. Profile-based checks (requires API call)
            if user_id:
                profile = self._get_profile(user_id)
                if profile:
                    # 3. Follower count
                    followers = profile.get("followers_count", 0)
                    if followers < self.min_follower_count:
                        logger.debug(
                            "Skipping @%s — %d followers < %d minimum",
                            username,
                            followers,
                            self.min_follower_count,
                        )
                        continue

                    # 4. Post count
                    post_count = profile.get("threads_count", 0)
                    if post_count < self.min_post_count:
                        logger.debug(
                            "Skipping @%s — %d posts < %d minimum",
                            username,
                            post_count,
                            self.min_post_count,
                        )
                        continue

                    # 5. Bio presence (light heuristic)
                    bio = profile.get("threads_biography", "")
                    if not bio or len(bio.strip()) < 5:
                        logger.debug("Skipping @%s — no bio", username)
                        continue

            passed.append(post)

        logger.info("Bot filter: %d/%d candidates passed", len(passed), len(candidates))
        return passed
