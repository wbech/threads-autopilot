"""Tests for the --output-token flag on refresh_token()."""

from unittest.mock import MagicMock, patch

import pytest

from src.main import refresh_token
from src.threads_client import ThreadsAPIError


@pytest.fixture
def mock_threads():
    client = MagicMock()
    client.refresh_token.return_value = "new_long_lived_token_abc123"
    return client


def test_refresh_default_logs_masked_token(mock_threads, capsys):
    """Default mode logs a masked token, does NOT print raw to stdout."""
    with patch("src.main.logger") as mock_logger:
        refresh_token(mock_threads)

    stdout = capsys.readouterr().out
    assert "new_long_lived_token_abc123" not in stdout
    assert stdout == ""
    mock_logger.info.assert_any_call("New token: %s...%s", "new_long", "c123")


def test_refresh_output_raw_prints_to_stdout(mock_threads, capsys):
    """output_raw=True prints the raw token to stdout."""
    refresh_token(mock_threads, output_raw=True)

    stdout = capsys.readouterr().out
    assert stdout.strip() == "new_long_lived_token_abc123"


def test_refresh_api_failure_exits(mock_threads):
    """API failure exits with code 1."""
    mock_threads.refresh_token.side_effect = ThreadsAPIError("expired")

    with pytest.raises(SystemExit) as exc_info:
        refresh_token(mock_threads)

    assert exc_info.value.code == 1
