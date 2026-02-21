"""Tests for commit_miner.py."""

from src.commit_miner import CommitMiner


class TestExtractHighlights:
    def test_filters_noise_commits(self):
        miner = CommitMiner()
        messages = [
            "Merge branch 'main' into feature",
            "bump version to 1.2.3",
            "update dependencies",
            "format code",
            "lint fixes",
            "fix typo in readme",
            "Add plan pause and resume feature",
            "Ship weekly adaptation engine",
        ]
        highlights = miner.extract_highlights(messages)

        assert "Add plan pause and resume feature" in highlights
        assert "Ship weekly adaptation engine" in highlights
        assert len(highlights) == 2

    def test_filters_short_messages(self):
        miner = CommitMiner()
        messages = ["wip", "fix", "Add comprehensive error handling to API layer"]
        highlights = miner.extract_highlights(messages)

        assert len(highlights) == 1
        assert highlights[0] == "Add comprehensive error handling to API layer"

    def test_deduplicates_similar_prefixes(self):
        miner = CommitMiner()
        messages = [
            "Add user authentication to the login",
            "Add user authentication to the API",
            "Implement caching for API responses",
        ]
        highlights = miner.extract_highlights(messages)

        # Both "Add user authentication to the" messages share a 30-char prefix
        assert len(highlights) == 2

    def test_caps_at_ten_highlights(self):
        miner = CommitMiner()
        messages = [f"Feature {i}: implement something unique {i}" for i in range(20)]
        highlights = miner.extract_highlights(messages)
        assert len(highlights) <= 10

    def test_empty_input(self):
        miner = CommitMiner()
        assert miner.extract_highlights([]) == []

    def test_all_noise_returns_empty(self):
        miner = CommitMiner()
        messages = [
            "Merge pull request #42",
            "bump deps",
            "format",
            "fixup",
            "WIP",
        ]
        highlights = miner.extract_highlights(messages)
        assert highlights == []
