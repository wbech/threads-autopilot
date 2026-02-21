"""Shared test fixtures."""

import json

import pytest

from src.state import StateManager


@pytest.fixture
def tmp_data_dir(tmp_path):
    """Create a temporary data directory with default state files."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    (data_dir / "posting_history.json").write_text("[]")
    (data_dir / "reply_targets.json").write_text(
        json.dumps({"date": "", "users_replied_to": [], "total_replies_today": 0})
    )
    (data_dir / "schedule_cursor.json").write_text(
        json.dumps({"last_posted_index": -1, "schedule_hash": ""})
    )

    return data_dir


@pytest.fixture
def state(tmp_data_dir):
    return StateManager(tmp_data_dir)


@pytest.fixture
def tmp_content_dir(tmp_path):
    """Create a temporary content directory."""
    content_dir = tmp_path / "content"
    content_dir.mkdir()
    return content_dir
