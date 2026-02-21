"""Tests for bot_filter.py."""

from unittest.mock import MagicMock

from src.bot_filter import BotFilter


def _make_threads_client(profiles=None):
    client = MagicMock()
    client.user_id = "own_123"

    profile_map = profiles or {}
    client.get_user_profile.side_effect = lambda uid: profile_map.get(uid, {})
    return client


class TestBotFilter:
    def test_skips_own_posts(self):
        client = _make_threads_client()
        bf = BotFilter(client, own_user_id="own_123")

        candidates = [{"id": "1", "username": "me", "user_id": "own_123"}]
        result = bf.filter(candidates)
        assert len(result) == 0

    def test_skips_already_replied_to(self):
        client = _make_threads_client()
        bf = BotFilter(client, own_user_id="own_123", already_replied_to=["alice"])

        candidates = [{"id": "1", "username": "alice", "user_id": "user_456"}]
        result = bf.filter(candidates)
        assert len(result) == 0

    def test_skips_low_followers(self):
        profiles = {
            "user_456": {
                "followers_count": 5,
                "threads_count": 50,
                "threads_biography": "Creator and builder",
            }
        }
        client = _make_threads_client(profiles)
        bf = BotFilter(client, own_user_id="own_123", min_follower_count=100)

        candidates = [{"id": "1", "username": "small_acct", "user_id": "user_456"}]
        result = bf.filter(candidates)
        assert len(result) == 0

    def test_skips_low_post_count(self):
        profiles = {
            "user_456": {
                "followers_count": 500,
                "threads_count": 2,
                "threads_biography": "Creator",
            }
        }
        client = _make_threads_client(profiles)
        bf = BotFilter(client, own_user_id="own_123", min_post_count=10)

        candidates = [{"id": "1", "username": "new_acct", "user_id": "user_456"}]
        result = bf.filter(candidates)
        assert len(result) == 0

    def test_skips_no_bio(self):
        profiles = {
            "user_456": {
                "followers_count": 500,
                "threads_count": 50,
                "threads_biography": "",
            }
        }
        client = _make_threads_client(profiles)
        bf = BotFilter(client, own_user_id="own_123")

        candidates = [{"id": "1", "username": "no_bio", "user_id": "user_456"}]
        result = bf.filter(candidates)
        assert len(result) == 0

    def test_passes_quality_account(self):
        profiles = {
            "user_456": {
                "followers_count": 500,
                "threads_count": 50,
                "threads_biography": "Designer and tech enthusiast",
            }
        }
        client = _make_threads_client(profiles)
        bf = BotFilter(client, own_user_id="own_123")

        candidates = [{"id": "1", "username": "good_user", "user_id": "user_456"}]
        result = bf.filter(candidates)
        assert len(result) == 1

    def test_caches_profile_lookups(self):
        profiles = {
            "user_456": {
                "followers_count": 500,
                "threads_count": 50,
                "threads_biography": "Creator",
            }
        }
        client = _make_threads_client(profiles)
        bf = BotFilter(client, own_user_id="own_123")

        candidates = [
            {"id": "1", "username": "user_a", "user_id": "user_456"},
            {"id": "2", "username": "user_b", "user_id": "user_456"},
        ]
        bf.filter(candidates)

        # Profile should only be fetched once due to caching
        assert client.get_user_profile.call_count == 1
