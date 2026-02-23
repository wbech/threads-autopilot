#!/usr/bin/env python3
"""OAuth helper — obtain a long-lived Threads API token in one command.

Opens the browser for authorization, then asks you to paste the redirect
URL to extract the code. Exchanges it for a long-lived token (60-day expiry).

Usage:
    python scripts/get_token.py --app-id ID --app-secret SECRET
    python scripts/get_token.py --app-id ID --app-secret SECRET --set-github-secret
"""

import argparse
import subprocess
import sys
import urllib.parse
import webbrowser

import requests

AUTHORIZE_URL = "https://threads.net/oauth/authorize"
TOKEN_URL = "https://graph.threads.net/oauth/access_token"
LONG_LIVED_URL = "https://graph.threads.net/access_token"
ME_URL = "https://graph.threads.net/v1.0/me"

SCOPES = (
    "threads_basic,"
    "threads_content_publish,"
    "threads_manage_replies,"
    "threads_read_replies"
)


def exchange_for_short_lived_token(
    code: str, app_id: str, app_secret: str, redirect_uri: str
) -> str:
    """Exchange authorization code for a short-lived token."""
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": app_id,
            "client_secret": app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code": code,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"Short-lived token exchange failed ({resp.status_code}): {resp.text}"
        )
    return resp.json()["access_token"]


def exchange_for_long_lived_token(short_token: str, app_secret: str) -> str:
    """Exchange short-lived token for a long-lived token (60-day expiry)."""
    resp = requests.get(
        LONG_LIVED_URL,
        params={
            "grant_type": "th_exchange_token",
            "client_secret": app_secret,
            "access_token": short_token,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"Long-lived token exchange failed ({resp.status_code}): {resp.text}"
        )
    data = resp.json()
    expires_in = data.get("expires_in", 0)
    print(f"Token expires in {expires_in // 86400} days", file=sys.stderr)
    return data["access_token"]


def fetch_user_info(token: str) -> dict:
    """Fetch user ID and username from the Threads API."""
    resp = requests.get(
        ME_URL,
        params={"fields": "id,username", "access_token": token},
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"User info fetch failed ({resp.status_code}): {resp.text}")
    return resp.json()


def set_github_secret(name: str, value: str) -> None:
    """Set a GitHub Actions secret via the gh CLI."""
    result = subprocess.run(
        ["gh", "secret", "set", name],
        input=value,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh secret set {name} failed: {result.stderr.strip()}")
    print(f"Set GitHub secret: {name}", file=sys.stderr)


def extract_code_from_url(url: str) -> str:
    """Extract the authorization code from a redirect URL."""
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    if "code" not in params:
        raise ValueError(
            "No 'code' parameter found in URL. "
            "Make sure you copied the full URL from your browser."
        )
    return params["code"][0]


def main():
    parser = argparse.ArgumentParser(
        description="Obtain a long-lived Threads API token via OAuth"
    )
    parser.add_argument("--app-id", required=True, help="Meta App ID")
    parser.add_argument("--app-secret", required=True, help="Meta App Secret")
    parser.add_argument(
        "--redirect-uri",
        default="https://oauth.pstmn.io/v1/callback",
        help="Redirect URI registered in Meta Developer Portal",
    )
    parser.add_argument(
        "--set-github-secret",
        action="store_true",
        help="Pipe token and user ID to gh secret set",
    )
    args = parser.parse_args()

    redirect_uri = args.redirect_uri

    # Build authorization URL
    auth_params = urllib.parse.urlencode(
        {
            "client_id": args.app_id,
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "response_type": "code",
        }
    )
    auth_url = f"{AUTHORIZE_URL}?{auth_params}"

    print("Opening browser for authorization...", file=sys.stderr)
    print(
        f"If the browser doesn't open, visit:\n{auth_url}\n",
        file=sys.stderr,
    )
    webbrowser.open(auth_url)

    print(
        "After authorizing, your browser will redirect to a URL that "
        "may not load.\nThat's expected — just copy the FULL URL from "
        "your browser's address bar\nand paste it here.\n",
        file=sys.stderr,
    )
    redirect_url = input("Paste redirect URL: ").strip()

    if not redirect_url:
        print("No URL provided.", file=sys.stderr)
        sys.exit(1)

    # Handle raw code pasted directly (no URL)
    if "://" not in redirect_url:
        code = redirect_url
    else:
        code = extract_code_from_url(redirect_url)

    print("Exchanging for tokens...", file=sys.stderr)

    # Exchange code → short-lived → long-lived
    short_token = exchange_for_short_lived_token(
        code, args.app_id, args.app_secret, redirect_uri
    )
    long_token = exchange_for_long_lived_token(short_token, args.app_secret)

    # Fetch user info
    user_info = fetch_user_info(long_token)
    user_id = user_info["id"]
    username = user_info.get("username", "unknown")

    print(f"\nUser: @{username} (ID: {user_id})", file=sys.stderr)

    if args.set_github_secret:
        set_github_secret("THREADS_ACCESS_TOKEN", long_token)
        set_github_secret("THREADS_USER_ID", user_id)
        print("\nGitHub secrets updated.", file=sys.stderr)
    else:
        print(f"\nTHREADS_ACCESS_TOKEN={long_token}")
        print(f"THREADS_USER_ID={user_id}")


if __name__ == "__main__":
    main()
