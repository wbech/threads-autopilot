"""Git commit mining — extracts high-level themes from commit messages."""

import logging
import re
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# Patterns to filter out noise commits
NOISE_PATTERNS = [
    r"^merge\s",
    r"^Merge\s",
    r"^bump\s",
    r"^update\s+dep",
    r"^chore\(deps\)",
    r"^format",
    r"^lint",
    r"^fix\s+typo",
    r"^fixup",
    r"^squash",
    r"^wip\b",
    r"^WIP\b",
]


class CommitMiner:
    def __init__(
        self,
        repo: str = "",
        days_lookback: int = 7,
        excluded_paths: list[str] | None = None,
        access_token: str = "",
    ):
        self.repo = repo
        self.days_lookback = days_lookback
        self.excluded_paths = excluded_paths or []
        self.access_token = access_token
        self._repo_dir: Path | None = None

    def _ensure_repo(self) -> Path:
        """Clone or pull the target repo to a temp directory."""
        if self._repo_dir and self._repo_dir.exists():
            # Pull latest
            subprocess.run(
                ["git", "pull", "--quiet"],
                cwd=self._repo_dir,
                capture_output=True,
                timeout=60,
            )
            return self._repo_dir

        if not self.repo:
            raise ValueError("No repo configured for commit mining")

        self._repo_dir = Path(tempfile.mkdtemp(prefix="threads-autopilot-"))

        # Build clone URL with optional auth
        if self.access_token:
            clone_url = (
                f"https://x-access-token:{self.access_token}@github.com/{self.repo}.git"
            )
        else:
            clone_url = f"https://github.com/{self.repo}.git"

        logger.info("Cloning %s", self.repo)
        result = subprocess.run(
            [
                "git",
                "clone",
                "--depth",
                "100",
                "--quiet",
                clone_url,
                str(self._repo_dir),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        if result.returncode != 0:
            raise RuntimeError(f"Failed to clone {self.repo}: {result.stderr}")

        return self._repo_dir

    def get_recent_commits(self) -> list[str]:
        """Get commit messages from the last N days."""
        repo_dir = self._ensure_repo()

        since = (
            datetime.now(timezone.utc) - timedelta(days=self.days_lookback)
        ).strftime("%Y-%m-%d")

        result = subprocess.run(
            [
                "git",
                "log",
                f"--since={since}",
                "--pretty=format:%s",
                "--no-merges",
            ],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode != 0:
            logger.error("git log failed: %s", result.stderr)
            return []

        messages = [
            line.strip() for line in result.stdout.strip().split("\n") if line.strip()
        ]
        return messages

    def extract_highlights(self, messages: list[str]) -> list[str]:
        """Filter noise and extract meaningful commit highlights."""
        noise_re = [re.compile(p, re.IGNORECASE) for p in NOISE_PATTERNS]

        meaningful = []
        for msg in messages:
            # Skip noise
            if any(r.search(msg) for r in noise_re):
                continue

            # Skip very short messages
            if len(msg) < 10:
                continue

            meaningful.append(msg)

        # Deduplicate similar messages (simple prefix check)
        unique = []
        seen_prefixes: set[str] = set()
        for msg in meaningful:
            prefix = msg[:30].lower()
            if prefix not in seen_prefixes:
                seen_prefixes.add(prefix)
                unique.append(msg)

        logger.info(
            "Extracted %d highlights from %d commits", len(unique), len(messages)
        )
        return unique[:10]  # Cap at 10 highlights

    def mine(self) -> list[str]:
        """Full pipeline: clone/pull, extract commits, return highlights."""
        try:
            messages = self.get_recent_commits()
            if not messages:
                logger.info("No recent commits found")
                return []
            return self.extract_highlights(messages)
        except Exception as e:
            logger.error("Commit mining failed: %s", e)
            return []
