"""Schedule writer — appends generated posts to schedule.md and creates PRs."""

import logging
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"


class ScheduleWriter:
    def __init__(
        self,
        schedule_file: Path,
        seeds_file: Path,
        base_dir: Path,
        token: str = "",
        repo: str = "",
    ):
        self.schedule_file = schedule_file
        self.seeds_file = seeds_file
        self.base_dir = base_dir
        self.token = token or os.environ.get("GITHUB_TOKEN", "")
        self.repo = repo or os.environ.get("GITHUB_REPOSITORY", "")

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def append_posts_to_schedule(self, content: dict[str, list[str]]) -> str:
        """Append generated posts to the schedule file.

        For each pillar, finds the `## Stream: PillarName` section and
        appends new posts at the end of that section. If the section
        doesn't exist, appends a new one.

        Returns the modified schedule text.
        """
        text = self.schedule_file.read_text()

        for pillar, posts in content.items():
            if not posts:
                continue

            new_block = "\n".join(f"\n{post}\n\n---" for post in posts)

            # Find the pillar section
            pattern = rf"(## Stream:\s*{re.escape(pillar)})"
            match = re.search(pattern, text)

            if match:
                # Find the end of this section (next ## Stream: or EOF)
                section_start = match.end()
                next_section = re.search(r"\n## Stream:", text[section_start:])
                if next_section:
                    insert_pos = section_start + next_section.start()
                else:
                    insert_pos = len(text)

                text = text[:insert_pos] + new_block + "\n" + text[insert_pos:]
            else:
                # Create new section at end
                text = text.rstrip() + f"\n\n## Stream: {pillar}\n{new_block}\n"

        return text

    def write_batch_to_branch(
        self, content: dict[str, list[str]], dry_run: bool = False
    ) -> str | None:
        """Create a branch, write posts to schedule.md, clear seeds, push, create PR.

        Returns the PR URL, or None on failure.
        """
        if not content:
            logger.info("No content to write")
            return None

        now = datetime.now(timezone.utc)
        branch_name = f"replenish/content-{now.strftime('%Y%m%d-%H%M')}"

        # Build commit message
        parts = []
        total = 0
        for pillar, posts in content.items():
            parts.append(f"{len(posts)} for {pillar}")
            total += len(posts)
        commit_msg = f"Replenish content: {', '.join(parts)}"

        if dry_run:
            logger.info("[DRY RUN] Would create branch: %s", branch_name)
            logger.info("[DRY RUN] Would commit: %s", commit_msg)
            for pillar, posts in content.items():
                for i, post in enumerate(posts, 1):
                    logger.info("[DRY RUN] %s #%d: %s", pillar, i, post[:80])
            return None

        # Modify schedule content
        new_schedule = self.append_posts_to_schedule(content)

        try:
            # Create and switch to branch
            subprocess.run(
                ["git", "checkout", "-b", branch_name],
                cwd=self.base_dir,
                check=True,
                capture_output=True,
            )

            # Write modified schedule
            self.schedule_file.write_text(new_schedule)

            # Clear seeds file
            if self.seeds_file.exists():
                self.seeds_file.write_text("# Content Seeds\n")

            # Stage, commit, push
            subprocess.run(
                ["git", "add", str(self.schedule_file), str(self.seeds_file)],
                cwd=self.base_dir,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "commit", "-m", commit_msg],
                cwd=self.base_dir,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "push", "-u", "origin", branch_name],
                cwd=self.base_dir,
                check=True,
                capture_output=True,
            )

            logger.info("Pushed branch %s", branch_name)

        except subprocess.CalledProcessError as e:
            logger.error("Git operation failed: %s", e.stderr)
            # Try to get back to the original branch
            subprocess.run(
                ["git", "checkout", "-"],
                cwd=self.base_dir,
                capture_output=True,
            )
            return None

        # Switch back to original branch
        subprocess.run(
            ["git", "checkout", "-"],
            cwd=self.base_dir,
            capture_output=True,
        )

        # Create PR
        pr_url = self._create_pr(branch_name, content, commit_msg)
        return pr_url

    def _create_pr(
        self,
        branch: str,
        content: dict[str, list[str]],
        title: str,
    ) -> str | None:
        """Create a GitHub PR for the replenishment branch."""
        if not self.token or not self.repo:
            logger.warning("GitHub token or repo not configured — skipping PR creation")
            return None

        # Build PR body with post previews
        body_parts = ["## Replenished Content\n"]
        for pillar, posts in content.items():
            body_parts.append(f"### {pillar} ({len(posts)} posts)\n")
            for i, post in enumerate(posts, 1):
                preview = post[:120] + "..." if len(post) > 120 else post
                body_parts.append(f"{i}. {preview}\n")
            body_parts.append("")

        body_parts.append("---\n")
        body_parts.append(
            "Review the posts in `content/schedule.md`. "
            "Edit any that need changes, then merge.\n\n"
            "*Generated by threads-autopilot pillar replenisher*"
        )

        body = "\n".join(body_parts)

        try:
            resp = requests.post(
                f"{GITHUB_API}/repos/{self.repo}/pulls",
                headers=self._headers(),
                json={
                    "title": title,
                    "body": body,
                    "head": branch,
                    "base": "main",
                },
                timeout=15,
            )
            resp.raise_for_status()
            pr_url = resp.json()["html_url"]
            logger.info("Created PR: %s", pr_url)
            return pr_url
        except requests.RequestException as e:
            logger.error("Failed to create PR: %s", e)
            return None
