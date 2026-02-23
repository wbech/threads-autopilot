"""Threads API wrapper — publish, reply, search, profile."""

import logging
import time

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://graph.threads.net/v1.0"

# Retry config
MAX_RETRIES = 3
RETRY_DELAY = 2  # seconds


class ThreadsAPIError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class ThreadsClient:
    def __init__(self, access_token: str, user_id: str):
        self.access_token = access_token
        self.user_id = user_id

    def _request(
        self, method: str, url: str, retries: int = MAX_RETRIES, **kwargs
    ) -> dict:
        """Make an API request with retry logic for transient failures."""
        params = kwargs.pop("params", {})
        params["access_token"] = self.access_token

        for attempt in range(retries):
            try:
                resp = requests.request(
                    method, url, params=params, timeout=30, **kwargs
                )
                if resp.status_code == 429:
                    wait = RETRY_DELAY * (attempt + 1)
                    logger.warning("Rate limited, waiting %ds", wait)
                    time.sleep(wait)
                    continue
                if resp.status_code >= 500:
                    wait = RETRY_DELAY * (attempt + 1)
                    logger.warning(
                        "Server error %d, retrying in %ds", resp.status_code, wait
                    )
                    time.sleep(wait)
                    continue
                if resp.status_code >= 400:
                    raise ThreadsAPIError(
                        f"Threads API error: {resp.status_code} {resp.text}",
                        status_code=resp.status_code,
                    )
                return resp.json()
            except requests.exceptions.Timeout:
                if attempt < retries - 1:
                    time.sleep(RETRY_DELAY)
                    continue
                raise ThreadsAPIError("Request timed out after retries")
            except requests.exceptions.ConnectionError:
                if attempt < retries - 1:
                    time.sleep(RETRY_DELAY)
                    continue
                raise ThreadsAPIError("Connection error after retries")

        raise ThreadsAPIError("Max retries exceeded")

    def publish(self, text: str) -> str:
        """Publish a new post. Returns the media ID.

        Two-step flow:
        1. Create media container
        2. Publish the container
        """
        # Step 1: Create container
        container = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads",
            params={"media_type": "TEXT", "text": text},
        )
        creation_id = container["id"]

        # Brief pause for container processing
        time.sleep(1)

        # Step 2: Publish
        result = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads_publish",
            params={"creation_id": creation_id},
        )
        media_id = result["id"]
        logger.info("Published post %s", media_id)
        return media_id

    def reply(self, reply_to_id: str, text: str) -> str:
        """Reply to an existing post. Returns the media ID."""
        # Step 1: Create reply container
        container = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads",
            params={
                "media_type": "TEXT",
                "text": text,
                "reply_to_id": reply_to_id,
            },
        )
        creation_id = container["id"]

        time.sleep(1)

        # Step 2: Publish
        result = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads_publish",
            params={"creation_id": creation_id},
        )
        media_id = result["id"]
        logger.info("Published reply %s to %s", media_id, reply_to_id)
        return media_id

    def publish_chain(self, texts: list[str]) -> list[str]:
        """Publish a thread chain — first text as a post, subsequent as replies.

        Returns list of media IDs for the entire chain.
        """
        if not texts:
            return []

        # First post is a standalone publish
        first_id = self.publish(texts[0])
        media_ids = [first_id]

        # Each subsequent post replies to the previous one
        previous_id = first_id
        for text in texts[1:]:
            reply_id = self.reply(previous_id, text)
            media_ids.append(reply_id)
            previous_id = reply_id

        logger.info("Published chain of %d posts", len(media_ids))
        return media_ids

    def get_post_replies(self, media_id: str) -> list[dict]:
        """Fetch replies to a specific post."""
        try:
            result = self._request(
                "GET",
                f"{BASE_URL}/{media_id}/replies",
                params={"fields": "id,text,username,timestamp"},
            )
            return result.get("data", [])
        except ThreadsAPIError:
            logger.debug("Could not fetch replies for %s", media_id)
            return []

    def quote_post(self, quoted_post_id: str, text: str) -> str:
        """Publish a quote post. Returns the media ID."""
        container = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads",
            params={
                "media_type": "TEXT",
                "text": text,
                "quote_post_id": quoted_post_id,
            },
        )
        creation_id = container["id"]
        time.sleep(1)

        result = self._request(
            "POST",
            f"{BASE_URL}/{self.user_id}/threads_publish",
            params={"creation_id": creation_id},
        )
        media_id = result["id"]
        logger.info("Published quote post %s quoting %s", media_id, quoted_post_id)
        return media_id

    def search(self, query: str, limit: int = 25) -> list[dict]:
        """Search for posts matching a query.

        Rate limit: 500 queries per 7-day window.
        Returns list of post objects with id, text, username, timestamp.
        """
        result = self._request(
            "GET",
            f"{BASE_URL}/threads_search",
            params={
                "q": query,
                "limit": limit,
                "fields": "id,text,username,timestamp",
            },
        )
        return result.get("data", [])

    def get_user_posts(self, limit: int = 20) -> list[dict]:
        """Fetch own recent posts for tone examples and manual post detection."""
        result = self._request(
            "GET",
            f"{BASE_URL}/{self.user_id}/threads",
            params={
                "limit": limit,
                "fields": "id,text,timestamp,is_reply",
            },
        )
        return result.get("data", [])

    def get_user_profile(self, user_id: str) -> dict:
        """Get a user's profile info: followers_count, threads_count, username, bio."""
        return self._request(
            "GET",
            f"{BASE_URL}/{user_id}",
            params={
                "fields": "id,username,threads_biography,threads_profile_picture_url",
            },
        )

    def get_post_insights(self, media_id: str) -> dict:
        """Fetch engagement metrics for a post."""
        try:
            result = self._request(
                "GET",
                f"{BASE_URL}/{media_id}/insights",
                params={"metric": "views,likes,replies,reposts,quotes"},
            )
            metrics = {}
            for item in result.get("data", []):
                values = item.get("values", [{}])
                metrics[item["name"]] = values[0].get("value", 0) if values else 0
            return metrics
        except ThreadsAPIError:
            logger.debug("Could not fetch insights for %s", media_id)
            return {}

    def refresh_token(self) -> str:
        """Refresh the long-lived access token (extends 60-day expiry).

        Returns the new token string.
        """
        result = self._request(
            "GET",
            f"{BASE_URL}/refresh_access_token",
            params={"grant_type": "th_refresh_token"},
        )
        new_token = result["access_token"]
        logger.info(
            "Token refreshed, expires in %d seconds", result.get("expires_in", 0)
        )
        return new_token
