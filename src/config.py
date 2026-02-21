"""Configuration loader for Threads Autopilot."""

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class ThreadsConfig:
    access_token: str = ""
    user_id: str = ""


@dataclass
class GeminiConfig:
    api_key: str = ""
    model: str = "gemini-2.5-flash"
    max_output_tokens: int = 1024


@dataclass
class ReplyConfig:
    keywords: list[str] = field(default_factory=list)
    max_replies_per_run: int = 5
    max_replies_per_day: int = 10
    min_follower_count: int = 100
    min_post_count: int = 10


@dataclass
class ContentConfig:
    schedule_file: str = "content/schedule.md"
    brand_guidelines_file: str = "content/brand_guidelines.md"
    max_posts_per_day: int = 2
    similarity_threshold: float = 0.85


@dataclass
class CommitMinerConfig:
    enabled: bool = False
    repo: str = ""
    days_lookback: int = 7
    excluded_paths: list[str] = field(default_factory=list)


@dataclass
class CadenceConfig:
    adaptive: bool = False


@dataclass
class Config:
    threads: ThreadsConfig = field(default_factory=ThreadsConfig)
    gemini: GeminiConfig = field(default_factory=GeminiConfig)
    reply: ReplyConfig = field(default_factory=ReplyConfig)
    content: ContentConfig = field(default_factory=ContentConfig)
    commit_miner: CommitMinerConfig = field(default_factory=CommitMinerConfig)
    cadence: CadenceConfig = field(default_factory=CadenceConfig)
    brand_guidelines: str = ""
    base_dir: Path = field(default_factory=lambda: Path.cwd())


def load_config(base_dir: Path | None = None) -> Config:
    """Load configuration from config.yml, env vars, and brand guidelines."""
    base_dir = base_dir or Path.cwd()
    config_path = base_dir / "config.yml"

    raw = {}
    if config_path.exists():
        with open(config_path) as f:
            raw = yaml.safe_load(f) or {}

    reply_raw = raw.get("reply", {})
    content_raw = raw.get("content", {})
    gemini_raw = raw.get("gemini", {})
    commit_raw = raw.get("commit_miner", {})
    cadence_raw = raw.get("cadence", {})

    config = Config(
        threads=ThreadsConfig(
            access_token=os.environ.get("THREADS_ACCESS_TOKEN", ""),
            user_id=os.environ.get("THREADS_USER_ID", ""),
        ),
        gemini=GeminiConfig(
            api_key=os.environ.get("GEMINI_API_KEY", ""),
            model=gemini_raw.get("model", "gemini-2.5-flash"),
            max_output_tokens=gemini_raw.get("max_output_tokens", 1024),
        ),
        reply=ReplyConfig(
            keywords=reply_raw.get("keywords", []),
            max_replies_per_run=reply_raw.get("max_replies_per_run", 5),
            max_replies_per_day=reply_raw.get("max_replies_per_day", 10),
            min_follower_count=reply_raw.get("min_follower_count", 100),
            min_post_count=reply_raw.get("min_post_count", 10),
        ),
        content=ContentConfig(
            schedule_file=content_raw.get("schedule_file", "content/schedule.md"),
            brand_guidelines_file=content_raw.get(
                "brand_guidelines_file", "content/brand_guidelines.md"
            ),
            max_posts_per_day=content_raw.get("max_posts_per_day", 2),
            similarity_threshold=content_raw.get("similarity_threshold", 0.85),
        ),
        commit_miner=CommitMinerConfig(
            enabled=commit_raw.get("enabled", False),
            repo=os.environ.get("COMMIT_MINE_REPO", commit_raw.get("repo", "")),
            days_lookback=commit_raw.get("days_lookback", 7),
            excluded_paths=commit_raw.get("excluded_paths", []),
        ),
        cadence=CadenceConfig(
            adaptive=cadence_raw.get("adaptive", False),
        ),
        base_dir=base_dir,
    )

    # Load brand guidelines
    guidelines_path = base_dir / config.content.brand_guidelines_file
    if guidelines_path.exists():
        config.brand_guidelines = guidelines_path.read_text()

    return config
