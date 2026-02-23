"""State management for Threads Autopilot — JSON files as database."""

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path


@dataclass
class PostingRecord:
    id: str  # UUID
    type: str  # scheduled | ai_original | ai_reply | manual
    status: str  # posted | pending_review | rejected
    content: str
    threads_post_id: str = ""
    reply_to_id: str = ""
    reply_to_username: str = ""
    source: str = ""  # e.g. "schedule:12" or "commit_miner" or "prompt"
    created_at: str = ""
    github_issue_number: int | None = None
    run_id: str = ""


@dataclass
class ReplyTargets:
    date: str = ""
    users_replied_to: list[str] = field(default_factory=list)
    total_replies_today: int = 0


@dataclass
class ScheduleCursor:
    last_posted_index: int = -1
    schedule_hash: str = ""


@dataclass
class EngagementRecord:
    threads_post_id: str
    post_type: str  # scheduled, ai_reply, ai_original, chain, quote
    source: str  # keyword or schedule index
    views: int = 0
    likes: int = 0
    replies: int = 0
    reposts: int = 0
    collected_at: str = ""
    posted_at: str = ""
    hour_of_day: int = -1
    day_of_week: str = ""


@dataclass
class ConversationTracker:
    date: str = ""
    conversations_today: int = 0
    replied_to_threads: list[str] = field(default_factory=list)


class StateManager:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _read_json(self, filename: str, default):
        path = self.data_dir / filename
        if not path.exists():
            return default
        with open(path) as f:
            return json.load(f)

    def _write_json(self, filename: str, data) -> None:
        path = self.data_dir / filename
        tmp_path = path.with_suffix(".tmp")
        with open(tmp_path, "w") as f:
            json.dump(data, f, indent=2, default=str)
            f.write("\n")
        os.replace(tmp_path, path)

    # --- Posting History ---

    def load_posting_history(self) -> list[PostingRecord]:
        raw = self._read_json("posting_history.json", [])
        records = []
        for item in raw:
            records.append(
                PostingRecord(
                    id=item.get("id", ""),
                    type=item.get("type", ""),
                    status=item.get("status", ""),
                    content=item.get("content", ""),
                    threads_post_id=item.get("threads_post_id", ""),
                    reply_to_id=item.get("reply_to_id", ""),
                    reply_to_username=item.get("reply_to_username", ""),
                    source=item.get("source", ""),
                    created_at=item.get("created_at", ""),
                    github_issue_number=item.get("github_issue_number"),
                    run_id=item.get("run_id", ""),
                )
            )
        return records

    def save_posting_history(self, records: list[PostingRecord]) -> None:
        self._write_json("posting_history.json", [asdict(r) for r in records])

    def add_posting_record(self, record: PostingRecord) -> None:
        history = self.load_posting_history()
        history.append(record)
        self.save_posting_history(history)

    def get_recent_posts(self, days: int = 30) -> list[PostingRecord]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        history = self.load_posting_history()
        recent = []
        for r in history:
            if r.created_at:
                try:
                    ts = datetime.fromisoformat(r.created_at)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts >= cutoff:
                        recent.append(r)
                except ValueError:
                    recent.append(r)
            else:
                recent.append(r)
        return recent

    def get_todays_posts(self) -> list[PostingRecord]:
        """Get posts from today (for daily budget tracking)."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        history = self.load_posting_history()
        return [
            r
            for r in history
            if r.created_at.startswith(today)
            and r.status == "posted"
            and r.type != "ai_reply"
        ]

    def get_todays_original_post_count(self) -> int:
        return len(self.get_todays_posts())

    # --- Reply Targets ---

    def load_reply_targets(self) -> ReplyTargets:
        raw = self._read_json(
            "reply_targets.json",
            {"date": "", "users_replied_to": [], "total_replies_today": 0},
        )
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        # Auto-reset when date changes
        if raw.get("date") != today:
            return ReplyTargets(date=today, users_replied_to=[], total_replies_today=0)
        return ReplyTargets(
            date=raw.get("date", ""),
            users_replied_to=raw.get("users_replied_to", []),
            total_replies_today=raw.get("total_replies_today", 0),
        )

    def save_reply_targets(self, targets: ReplyTargets) -> None:
        self._write_json("reply_targets.json", asdict(targets))

    def record_reply(self, username: str) -> None:
        targets = self.load_reply_targets()
        if username not in targets.users_replied_to:
            targets.users_replied_to.append(username)
        targets.total_replies_today += 1
        self.save_reply_targets(targets)

    # --- Schedule Cursor ---

    def load_schedule_cursor(self) -> ScheduleCursor:
        raw = self._read_json(
            "schedule_cursor.json", {"last_posted_index": -1, "schedule_hash": ""}
        )
        return ScheduleCursor(
            last_posted_index=raw.get("last_posted_index", -1),
            schedule_hash=raw.get("schedule_hash", ""),
        )

    def save_schedule_cursor(self, cursor: ScheduleCursor) -> None:
        self._write_json("schedule_cursor.json", asdict(cursor))

    # --- Engagement Stats ---

    def load_engagement_stats(self) -> list[EngagementRecord]:
        raw = self._read_json("engagement_stats.json", [])
        return [
            EngagementRecord(
                threads_post_id=item.get("threads_post_id", ""),
                post_type=item.get("post_type", ""),
                source=item.get("source", ""),
                views=item.get("views", 0),
                likes=item.get("likes", 0),
                replies=item.get("replies", 0),
                reposts=item.get("reposts", 0),
                collected_at=item.get("collected_at", ""),
                posted_at=item.get("posted_at", ""),
                hour_of_day=item.get("hour_of_day", -1),
                day_of_week=item.get("day_of_week", ""),
            )
            for item in raw
        ]

    def save_engagement_stats(self, records: list[EngagementRecord]) -> None:
        self._write_json("engagement_stats.json", [asdict(r) for r in records])

    def add_engagement_record(self, record: EngagementRecord) -> None:
        stats = self.load_engagement_stats()
        stats.append(record)
        self.save_engagement_stats(stats)

    def get_tracked_post_ids(self) -> set[str]:
        stats = self.load_engagement_stats()
        return {r.threads_post_id for r in stats}

    # --- Champions ---

    def load_champions(self) -> dict[str, dict]:
        return self._read_json("champions.json", {})

    def save_champions(self, champions: dict[str, dict]) -> None:
        self._write_json("champions.json", champions)

    def update_champion(self, username: str) -> None:
        champions = self.load_champions()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if username in champions:
            champions[username]["interactions"] += 1
            champions[username]["last_seen"] = today
        else:
            champions[username] = {
                "interactions": 1,
                "first_seen": today,
                "last_seen": today,
            }
        self.save_champions(champions)

    def get_champion_usernames(self, min_interactions: int = 3) -> set[str]:
        champions = self.load_champions()
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        result = set()
        for username, data in champions.items():
            if data.get("interactions", 0) >= min_interactions:
                last_seen = data.get("last_seen", "")
                try:
                    ts = datetime.fromisoformat(last_seen)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                    if ts >= cutoff:
                        result.add(username)
                except ValueError:
                    pass
        return result

    # --- Conversation Tracker ---

    def load_conversation_tracker(self) -> ConversationTracker:
        raw = self._read_json(
            "conversations.json",
            {"date": "", "conversations_today": 0, "replied_to_threads": []},
        )
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if raw.get("date") != today:
            return ConversationTracker(
                date=today, conversations_today=0, replied_to_threads=[]
            )
        return ConversationTracker(
            date=raw.get("date", ""),
            conversations_today=raw.get("conversations_today", 0),
            replied_to_threads=raw.get("replied_to_threads", []),
        )

    def save_conversation_tracker(self, tracker: ConversationTracker) -> None:
        self._write_json("conversations.json", asdict(tracker))

    def record_conversation_followup(self, thread_id: str) -> None:
        tracker = self.load_conversation_tracker()
        tracker.conversations_today += 1
        if thread_id not in tracker.replied_to_threads:
            tracker.replied_to_threads.append(thread_id)
        self.save_conversation_tracker(tracker)

    # --- Angle History ---

    def load_angle_history(self) -> dict[str, list[dict]]:
        """Load angle usage history per pillar from data/angle_history.json."""
        return self._read_json("angle_history.json", {})

    def save_angle_history(self, history: dict[str, list[dict]]) -> None:
        self._write_json("angle_history.json", history)

    def record_angle_usage(self, pillar: str, angle: str, preview: str) -> None:
        """Append an angle usage record for a pillar."""
        history = self.load_angle_history()
        if pillar not in history:
            history[pillar] = []
        history[pillar].append(
            {
                "angle": angle,
                "preview": preview[:80],
                "used_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.save_angle_history(history)

    def get_least_used_angles(
        self, pillar: str, all_angles: list[str], count: int
    ) -> list[str]:
        """Return the N least-recently-used angles for a pillar."""
        history = self.load_angle_history()
        pillar_history = history.get(pillar, [])

        # Build usage count per angle
        usage_counts: dict[str, int] = {a: 0 for a in all_angles}
        for record in pillar_history:
            angle = record.get("angle", "")
            if angle in usage_counts:
                usage_counts[angle] += 1

        # Sort by usage count (ascending), then by original list order
        sorted_angles = sorted(
            all_angles, key=lambda a: (usage_counts.get(a, 0), all_angles.index(a))
        )
        return sorted_angles[:count]
