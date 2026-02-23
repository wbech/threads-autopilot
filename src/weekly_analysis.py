"""Weekly performance analysis — fetches engagement data and creates a report."""

import logging
import os
from datetime import datetime, timedelta, timezone

from src.engagement_tracker import EngagementTracker
from src.keyword_discovery import KeywordDiscovery
from src.state import PostingRecord, StateManager
from src.threads_client import ThreadsClient

logger = logging.getLogger(__name__)


def _engagement_score(metrics: dict) -> int:
    """Weighted engagement score: replies > reposts > likes."""
    return (
        metrics.get("replies", 0) * 3
        + metrics.get("reposts", 0) * 2
        + metrics.get("likes", 0)
    )


def analyze_week(
    threads: ThreadsClient,
    state: StateManager,
) -> str:
    """Analyze the past 7 days of posting activity. Returns markdown report."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    history = state.load_posting_history()

    # Filter to last 7 days
    recent: list[tuple[PostingRecord, dict]] = []
    for record in history:
        if record.status not in ("posted",):
            continue
        if not record.created_at:
            continue
        try:
            ts = datetime.fromisoformat(record.created_at)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts < cutoff:
                continue
        except ValueError:
            continue

        # Fetch engagement
        metrics = {}
        if record.threads_post_id:
            metrics = threads.get_post_insights(record.threads_post_id)

        recent.append((record, metrics))

    if not recent:
        return _empty_report()

    # Split by type
    posts = [(r, m) for r, m in recent if r.type != "ai_reply"]
    replies = [(r, m) for r, m in recent if r.type == "ai_reply"]

    # Aggregate reply performance by keyword
    keyword_stats: dict[str, dict] = {}
    for record, metrics in replies:
        keyword = record.source.removeprefix("reply:") if record.source else "unknown"
        if keyword not in keyword_stats:
            keyword_stats[keyword] = {
                "count": 0,
                "total_likes": 0,
                "total_replies": 0,
                "total_views": 0,
            }
        stats = keyword_stats[keyword]
        stats["count"] += 1
        stats["total_likes"] += metrics.get("likes", 0)
        stats["total_replies"] += metrics.get("replies", 0)
        stats["total_views"] += metrics.get("views", 0)

    # Sort posts by engagement
    scored_posts = [(r, m, _engagement_score(m)) for r, m in posts]
    scored_posts.sort(key=lambda x: x[2], reverse=True)

    # Build report
    period_start = cutoff.strftime("%b %d")
    period_end = datetime.now(timezone.utc).strftime("%b %d, %Y")

    lines = [
        f"## Weekly Threads Report: {period_start} - {period_end}",
        "",
        f"**Posts:** {len(posts)} | **Replies:** {len(replies)}",
        "",
    ]

    # Top posts
    if scored_posts:
        lines.append("### Top Posts by Engagement")
        lines.append("")
        for record, metrics, score in scored_posts[:5]:
            preview = record.content[:80].replace("\n", " ")
            views = metrics.get("views", 0)
            likes = metrics.get("likes", 0)
            replies_count = metrics.get("replies", 0)
            reposts = metrics.get("reposts", 0)
            lines.append(
                f"- **{preview}...**"
                f"\n  {views} views | {likes} likes | "
                f"{replies_count} replies | {reposts} reposts"
            )
        lines.append("")

    # Keyword performance
    if keyword_stats:
        lines.append("### Reply Keyword Performance")
        lines.append("")
        lines.append("| Keyword | Replies Sent | Avg Likes | Avg Replies | Avg Views |")
        lines.append("|---------|-------------|-----------|-------------|-----------|")

        sorted_keywords = sorted(
            keyword_stats.items(),
            key=lambda x: x[1]["total_likes"] / max(x[1]["count"], 1),
            reverse=True,
        )
        for keyword, stats in sorted_keywords:
            count = stats["count"]
            avg_likes = stats["total_likes"] / max(count, 1)
            avg_replies = stats["total_replies"] / max(count, 1)
            avg_views = stats["total_views"] / max(count, 1)
            lines.append(
                f"| {keyword} | {count} | "
                f"{avg_likes:.1f} | {avg_replies:.1f} | {avg_views:.0f} |"
            )
        lines.append("")

    # Engagement by content type
    tracker = EngagementTracker(threads, state)
    type_scores = tracker.get_content_type_scores()
    if type_scores:
        lines.append("### Engagement by Content Type")
        lines.append("")
        for ctype, avg_score in sorted(
            type_scores.items(), key=lambda x: x[1], reverse=True
        ):
            lines.append(f"- **{ctype}:** {avg_score:.1f} avg engagement score")
        lines.append("")

    # Champions
    champions = state.load_champions()
    if champions:
        top_champions = sorted(
            champions.items(),
            key=lambda x: x[1].get("interactions", 0),
            reverse=True,
        )[:5]
        lines.append("### Your Champions")
        lines.append("")
        for username, data in top_champions:
            interactions = data.get("interactions", 0)
            first = data.get("first_seen", "?")
            lines.append(
                f"- **@{username}** — {interactions} interactions (since {first})"
            )
        lines.append("")

    # Optimal posting times
    timing = tracker.get_timing_stats()
    by_hour = timing.get("by_hour", {})
    by_day = timing.get("by_day", {})
    if by_hour or by_day:
        lines.append("### Optimal Posting Times")
        lines.append("")
        if by_day:
            best_day = max(by_day.items(), key=lambda x: x[1])
            worst_day = min(by_day.items(), key=lambda x: x[1])
            lines.append(
                f"- **Best day:** {best_day[0]} ({best_day[1]:.1f} avg engagement)"
            )
            if best_day[0] != worst_day[0]:
                lines.append(
                    f"- **Weakest day:** {worst_day[0]}"
                    f" ({worst_day[1]:.1f} avg engagement)"
                )
        if by_hour:
            best_hour = max(by_hour.items(), key=lambda x: x[1])
            lines.append(
                f"- **Best hour (UTC):** {best_hour[0]}:00"
                f" ({best_hour[1]:.1f} avg engagement)"
            )
        lines.append("")

    # Keyword suggestions
    try:
        from src.gemini_client import GeminiClient

        gemini_key = os.environ.get("GEMINI_API_KEY", "")
        if gemini_key:
            gemini = GeminiClient(api_key=gemini_key)
            discovery = KeywordDiscovery(threads, gemini, state)
            suggestions = discovery.discover()
            if suggestions:
                lines.append("### Suggested Keywords")
                lines.append("")
                for s in suggestions:
                    lines.append(f'- **"{s["keyword"]}"** — {s["reason"]}')
                lines.append("")
    except Exception as e:
        logger.debug("Keyword discovery skipped: %s", e)

    # Recommendations
    lines.append("### Recommendations")
    lines.append("")

    if keyword_stats:
        best = sorted_keywords[0] if sorted_keywords else None
        worst = sorted_keywords[-1] if len(sorted_keywords) > 1 else None
        if best:
            lines.append(
                f'- **Best keyword:** "{best[0]}" — consider increasing '
                f"reply volume for this topic"
            )
        if worst and worst[1]["total_likes"] == 0 and worst[1]["count"] > 0:
            lines.append(
                f'- **Consider replacing:** "{worst[0]}" — '
                f"{worst[1]['count']} replies sent with zero engagement"
            )

    if len(posts) < 7:
        lines.append(
            f"- **Post volume:** {len(posts)} posts this week. "
            f"Threads rewards 3-7 posts/week for visibility."
        )

    total_views = sum(m.get("views", 0) for _, m in recent)
    total_likes = sum(m.get("likes", 0) for _, m in recent)
    if total_views > 0:
        engagement_rate = total_likes / total_views * 100
        lines.append(f"- **Engagement rate:** {engagement_rate:.1f}% (likes/views)")

    lines.append("")
    return "\n".join(lines)


def _empty_report() -> str:
    return "## Weekly Threads Report\n\n" "No posting activity in the past 7 days.\n"


def create_github_issue(report: str) -> None:
    """Create a GitHub Issue with the weekly report."""
    import requests

    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")

    if not token or not repo:
        logger.warning(
            "GITHUB_TOKEN or GITHUB_REPOSITORY not set, skipping issue creation"
        )
        print(report)
        return

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    resp = requests.post(
        f"https://api.github.com/repos/{repo}/issues",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        json={
            "title": f"Weekly Threads Report — {today}",
            "body": report,
            "labels": ["weekly-report"],
        },
        timeout=30,
    )

    if resp.status_code == 201:
        logger.info("Created weekly report issue: %s", resp.json().get("html_url"))
    else:
        logger.error("Failed to create issue: %s %s", resp.status_code, resp.text)
        print(report)
