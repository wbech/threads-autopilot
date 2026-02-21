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
