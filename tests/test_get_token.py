"""Tests for the OAuth helper exchange functions in scripts/get_token.py."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Import get_token from scripts/ (not a package)
_spec = importlib.util.spec_from_file_location(
    "get_token", Path(__file__).resolve().parents[1] / "scripts" / "get_token.py"
)
get_token = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(get_token)


class TestExchangeForShortLivedToken:
    def test_success(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"access_token": "short_token_123"}

        with patch.object(
            get_token.requests, "post", return_value=mock_resp
        ) as mock_post:
            token = get_token.exchange_for_short_lived_token(
                code="auth_code",
                app_id="app123",
                app_secret="secret456",
                redirect_uri="https://localhost:8888/callback",
            )

        assert token == "short_token_123"
        mock_post.assert_called_once_with(
            get_token.TOKEN_URL,
            data={
                "client_id": "app123",
                "client_secret": "secret456",
                "grant_type": "authorization_code",
                "redirect_uri": "https://localhost:8888/callback",
                "code": "auth_code",
            },
            timeout=30,
        )

    def test_non_200_raises(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 400
        mock_resp.text = "Invalid code"

        with patch.object(get_token.requests, "post", return_value=mock_resp):
            with pytest.raises(RuntimeError, match="Short-lived token exchange failed"):
                get_token.exchange_for_short_lived_token(
                    code="bad_code",
                    app_id="app123",
                    app_secret="secret456",
                    redirect_uri="https://localhost:8888/callback",
                )


class TestExtractCodeFromUrl:
    def test_extracts_code(self):
        url = "https://localhost:8888/callback?code=abc123def#_"
        assert get_token.extract_code_from_url(url) == "abc123def"

    def test_missing_code_raises(self):
        url = "https://localhost:8888/callback?error=access_denied"
        with pytest.raises(ValueError, match="No 'code' parameter"):
            get_token.extract_code_from_url(url)


class TestExchangeForLongLivedToken:
    def test_success(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "access_token": "long_token_789",
            "expires_in": 5184000,
        }

        with patch.object(
            get_token.requests, "get", return_value=mock_resp
        ) as mock_get:
            token = get_token.exchange_for_long_lived_token(
                short_token="short_token_123",
                app_secret="secret456",
            )

        assert token == "long_token_789"
        mock_get.assert_called_once_with(
            get_token.LONG_LIVED_URL,
            params={
                "grant_type": "th_exchange_token",
                "client_secret": "secret456",
                "access_token": "short_token_123",
            },
            timeout=30,
        )

    def test_non_200_raises(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.text = "Invalid token"

        with patch.object(get_token.requests, "get", return_value=mock_resp):
            with pytest.raises(RuntimeError, match="Long-lived token exchange failed"):
                get_token.exchange_for_long_lived_token(
                    short_token="bad_token",
                    app_secret="secret456",
                )
