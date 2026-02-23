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
    pillar_schedule: dict[str, list[str]] = field(default_factory=dict)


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
class ConversationConfig:
    enabled: bool = True
    max_followups_per_day: int = 3
    lookback_hours: int = 48


@dataclass
class QuoteConfig:
    enabled: bool = True
    max_quotes_per_day: int = 1
    min_likes_to_quote: int = 5


@dataclass
class EngagementConfig:
    collection_enabled: bool = True
    keyword_weighting: bool = True


@dataclass
class KeywordDiscoveryConfig:
    enabled: bool = True
    max_candidates: int = 5


@dataclass
class ReplenishmentConfig:
    pillar_low_threshold: int = 3
    batch_size: int = 3
    max_retries_per_post: int = 2
    angles: list[str] = field(
        default_factory=lambda: [
            "personal story or anecdote",
            "science-based insight or research finding",
            "myth-busting or contrarian take",
            "beginner-friendly tip or explainer",
            "philosophical reflection",
            "tactical how-to",
            "community observation or trend",
            "behind-the-decision reflection",
        ]
    )


@dataclass
class Config:
    threads: ThreadsConfig = field(default_factory=ThreadsConfig)
    gemini: GeminiConfig = field(default_factory=GeminiConfig)
    reply: ReplyConfig = field(default_factory=ReplyConfig)
    content: ContentConfig = field(default_factory=ContentConfig)
    commit_miner: CommitMinerConfig = field(default_factory=CommitMinerConfig)
    cadence: CadenceConfig = field(default_factory=CadenceConfig)
    conversations: ConversationConfig = field(default_factory=ConversationConfig)
    quotes: QuoteConfig = field(default_factory=QuoteConfig)
    engagement: EngagementConfig = field(default_factory=EngagementConfig)
    keyword_discovery: KeywordDiscoveryConfig = field(
        default_factory=KeywordDiscoveryConfig
    )
    replenishment: ReplenishmentConfig = field(default_factory=ReplenishmentConfig)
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
    conversation_raw = raw.get("conversations", {})
    quote_raw = raw.get("quotes", {})
    engagement_raw = raw.get("engagement", {})
    keyword_raw = raw.get("keyword_discovery", {})
    replenish_raw = raw.get("replenishment", {})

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
            pillar_schedule=content_raw.get("pillar_schedule", {}),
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
        conversations=ConversationConfig(
            enabled=conversation_raw.get("enabled", True),
            max_followups_per_day=conversation_raw.get("max_followups_per_day", 3),
            lookback_hours=conversation_raw.get("lookback_hours", 48),
        ),
        quotes=QuoteConfig(
            enabled=quote_raw.get("enabled", True),
            max_quotes_per_day=quote_raw.get("max_quotes_per_day", 1),
            min_likes_to_quote=quote_raw.get("min_likes_to_quote", 5),
        ),
        engagement=EngagementConfig(
            collection_enabled=engagement_raw.get("collection_enabled", True),
            keyword_weighting=engagement_raw.get("keyword_weighting", True),
        ),
        keyword_discovery=KeywordDiscoveryConfig(
            enabled=keyword_raw.get("enabled", True),
            max_candidates=keyword_raw.get("max_candidates", 5),
        ),
        replenishment=ReplenishmentConfig(
            pillar_low_threshold=replenish_raw.get("pillar_low_threshold", 3),
            batch_size=replenish_raw.get("batch_size", 3),
            max_retries_per_post=replenish_raw.get("max_retries_per_post", 2),
            angles=replenish_raw.get("angles", ReplenishmentConfig().angles),
        ),
        base_dir=base_dir,
    )

    # Load brand guidelines
    guidelines_path = base_dir / config.content.brand_guidelines_file
    if guidelines_path.exists():
        config.brand_guidelines = guidelines_path.read_text()

    return config
