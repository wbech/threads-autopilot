"""Orchestrator — single run entry point for Threads Autopilot."""

import argparse
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from src.commit_miner import CommitMiner
from src.config import load_config
from src.content_manager import ContentManager
from src.conversation_engine import ConversationEngine
from src.duplication_checker import DuplicationChecker
from src.engagement_tracker import EngagementTracker
from src.gemini_client import GeminiClient
from src.pillar_replenisher import PillarReplenisher
from src.post_generator import PostGenerator
from src.quote_engine import QuoteEngine
from src.reply_engine import ReplyEngine
from src.review_queue import ReviewQueue
from src.schedule_writer import ScheduleWriter
from src.state import PostingRecord, StateManager
from src.threads_client import ThreadsAPIError, ThreadsClient
from src.weekly_analysis import analyze_week, create_github_issue

logger = logging.getLogger(__name__)


def sync_manual_activity(
    threads: ThreadsClient, state: StateManager, run_id: str
) -> int:
    """Detect and log manual posts not tracked in posting history.

    Returns count of manual posts found today.
    """
    try:
        recent_api_posts = threads.get_user_posts(limit=20)
    except ThreadsAPIError as e:
        logger.warning("Could not fetch recent posts for sync: %s", e)
        return 0

    history = state.load_posting_history()
    known_ids = {r.threads_post_id for r in history if r.threads_post_id}

    manual_count = 0

    for post in recent_api_posts:
        post_id = post.get("id", "")
        if not post_id or post_id in known_ids:
            continue

        timestamp = post.get("timestamp", "")

        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="manual",
            status="posted",
            content=post.get("text", ""),
            threads_post_id=post_id,
            source="manual_detection",
            created_at=timestamp,
            run_id=run_id,
        )
        state.add_posting_record(record)
        manual_count += 1

        is_reply = post.get("is_reply", False)
        if is_reply:
            state.record_reply(f"manual_{post_id}")

        logger.info("Detected manual %s: %s", "reply" if is_reply else "post", post_id)

    if manual_count:
        logger.info("Synced %d manual posts from today", manual_count)

    return manual_count


def post_phase(
    threads: ThreadsClient,
    gemini: GeminiClient,
    state: StateManager,
    content_mgr: ContentManager,
    dedup: DuplicationChecker,
    review_queue: ReviewQueue,
    commit_miner: CommitMiner | None,
    max_posts_per_day: int,
    dry_run: bool,
    run_id: str,
    pillar_schedule: dict | None = None,
) -> None:
    """Handle the posting phase: approved reviews, scheduled posts, AI generation."""
    today_count = state.get_todays_original_post_count()
    if today_count >= max_posts_per_day:
        logger.info("Daily post budget reached (%d/%d)", today_count, max_posts_per_day)
        return

    # 1. Check for approved review queue items
    approved = review_queue.get_approved_posts()
    for item in approved:
        if today_count >= max_posts_per_day:
            break

        content = item["content"]
        recent = state.get_recent_posts(days=30)
        is_dup, reason = dedup.is_duplicate(content, recent)
        if is_dup:
            logger.info("Approved post is duplicate: %s", reason)
            review_queue.close_issue(item["number"], posted=False)
            continue

        record = PostingRecord(
            id=str(uuid.uuid4()),
            type="ai_original",
            status="posted",
            content=content,
            source="review_queue",
            created_at=datetime.now(timezone.utc).isoformat(),
            github_issue_number=item["number"],
            run_id=run_id,
        )

        if dry_run:
            logger.info("[DRY RUN] Would post approved: %s", content[:80])
            record.status = "dry_run"
        else:
            try:
                media_id = threads.publish(content)
                record.threads_post_id = media_id
                review_queue.close_issue(item["number"], posted=True)
            except ThreadsAPIError as e:
                logger.error("Failed to post approved content: %s", e)
                continue

        state.add_posting_record(record)
        today_count += 1

    if today_count >= max_posts_per_day:
        return

    # 2. Try scheduled post
    day_of_week = datetime.now(timezone.utc).strftime("%A")
    scheduled = content_mgr.next_scheduled_post(
        day_of_week=day_of_week, pillar_schedule=pillar_schedule
    )
    if scheduled:
        recent = state.get_recent_posts(days=30)
        is_dup, reason = dedup.is_duplicate(scheduled.content, recent)
        if is_dup:
            logger.info("Scheduled post is duplicate: %s — skipping", reason)
            content_mgr.mark_posted(scheduled)
        elif scheduled.is_chain:
            # Thread chain post
            record = PostingRecord(
                id=str(uuid.uuid4()),
                type="chain",
                status="posted",
                content=scheduled.content,
                source=f"schedule:{scheduled.index}",
                created_at=datetime.now(timezone.utc).isoformat(),
                run_id=run_id,
            )

            if dry_run:
                logger.info(
                    "[DRY RUN] Would post chain #%d (%s, %d parts): %s",
                    scheduled.index,
                    scheduled.stream,
                    len(scheduled.chain),
                    scheduled.content[:80],
                )
                record.status = "dry_run"
            else:
                try:
                    media_ids = threads.publish_chain(scheduled.chain)
                    record.threads_post_id = media_ids[0] if media_ids else ""
                except ThreadsAPIError as e:
                    logger.error("Failed to post chain: %s", e)
                    return

            state.add_posting_record(record)
            content_mgr.mark_posted(scheduled)
        else:
            record = PostingRecord(
                id=str(uuid.uuid4()),
                type="scheduled",
                status="posted",
                content=scheduled.content,
                source=f"schedule:{scheduled.index}",
                created_at=datetime.now(timezone.utc).isoformat(),
                run_id=run_id,
            )

            if dry_run:
                logger.info(
                    "[DRY RUN] Would post scheduled #%d (%s): %s",
                    scheduled.index,
                    scheduled.stream,
                    scheduled.content[:80],
                )
                record.status = "dry_run"
            else:
                try:
                    media_id = threads.publish(scheduled.content)
                    record.threads_post_id = media_id
                except ThreadsAPIError as e:
                    logger.error("Failed to post scheduled content: %s", e)
                    return

            state.add_posting_record(record)
            content_mgr.mark_posted(scheduled)
        return

    # 3. Schedule exhausted — generate AI post for review
    logger.info("Schedule exhausted, generating AI post for review")
    generator = PostGenerator(
        gemini=gemini,
        state=state,
        dedup=dedup,
        review_queue=review_queue,
        commit_miner=commit_miner,
        dry_run=dry_run,
        run_id=run_id,
    )
    generator.generate()


def reply_phase(
    threads: ThreadsClient,
    gemini: GeminiClient,
    state: StateManager,
    dedup: DuplicationChecker,
    keywords: list[str],
    max_replies_per_run: int,
    max_replies_per_day: int,
    min_follower_count: int,
    min_post_count: int,
    dry_run: bool,
    run_id: str,
    keyword_scores: dict[str, float] | None = None,
    champion_usernames: set[str] | None = None,
) -> None:
    """Handle the reply phase."""
    engine = ReplyEngine(
        threads=threads,
        gemini=gemini,
        state=state,
        dedup=dedup,
        keywords=keywords,
        max_replies_per_run=max_replies_per_run,
        max_replies_per_day=max_replies_per_day,
        min_follower_count=min_follower_count,
        min_post_count=min_post_count,
        dry_run=dry_run,
        run_id=run_id,
        keyword_scores=keyword_scores,
        champion_usernames=champion_usernames,
    )
    engine.run()


def quote_phase(
    threads: ThreadsClient,
    gemini: GeminiClient,
    state: StateManager,
    dedup: DuplicationChecker,
    keywords: list[str],
    max_quotes_per_day: int,
    min_likes_to_quote: int,
    dry_run: bool,
    run_id: str,
) -> None:
    """Handle the quote post phase."""
    engine = QuoteEngine(
        threads=threads,
        gemini=gemini,
        state=state,
        dedup=dedup,
        keywords=keywords,
        max_quotes_per_day=max_quotes_per_day,
        min_likes_to_quote=min_likes_to_quote,
        dry_run=dry_run,
        run_id=run_id,
    )
    engine.run()


def conversation_phase(
    threads: ThreadsClient,
    gemini: GeminiClient,
    state: StateManager,
    max_followups_per_day: int,
    lookback_hours: int,
    dry_run: bool,
) -> None:
    """Handle the conversation continuation phase."""
    engine = ConversationEngine(
        threads=threads,
        gemini=gemini,
        state=state,
        max_followups_per_day=max_followups_per_day,
        lookback_hours=lookback_hours,
        dry_run=dry_run,
    )
    engine.run()


def refresh_token(threads: ThreadsClient, output_raw: bool = False) -> None:
    """Refresh the Threads API token.

    When output_raw is True, prints the raw token to stdout so callers
    (e.g. CI workflows) can capture it.  Logging goes to stderr.
    """
    try:
        new_token = threads.refresh_token()
        if output_raw:
            print(new_token)
        else:
            logger.info("New token: %s...%s", new_token[:8], new_token[-4:])
            logger.info("Update the THREADS_ACCESS_TOKEN secret with this new token.")
    except ThreadsAPIError as e:
        logger.error("Token refresh failed: %s", e)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Threads Autopilot")
    parser.add_argument(
        "--mode",
        choices=["full", "post-only", "reply-only", "dry-run"],
        default="full",
        help="Run mode (default: full)",
    )
    parser.add_argument(
        "--refresh-token",
        action="store_true",
        help="Refresh the Threads API token and exit",
    )
    parser.add_argument(
        "--output-token",
        action="store_true",
        help="With --refresh-token: print raw token to stdout (for CI)",
    )
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="Run weekly performance analysis and exit",
    )
    parser.add_argument(
        "--replenish",
        nargs="*",
        metavar="PILLAR",
        default=None,
        help="Generate content for low/seed-matching pillars "
        "(auto-detect if none specified)",
    )
    parser.add_argument(
        "--seeds-file",
        type=Path,
        default=None,
        help="Path to seeds file (default: content/seeds.md)",
    )
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=None,
        help="Base directory for config and content files",
    )
    args = parser.parse_args()

    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Load config
    config = load_config(args.base_dir)
    run_id = str(uuid.uuid4())[:8]
    dry_run = args.mode == "dry-run"

    logger.info("=== Threads Autopilot run %s (mode=%s) ===", run_id, args.mode)

    # Validate required config
    if not config.threads.access_token or not config.threads.user_id:
        logger.error("THREADS_ACCESS_TOKEN and THREADS_USER_ID are required")
        sys.exit(1)

    # Init clients
    threads = ThreadsClient(config.threads.access_token, config.threads.user_id)

    # Token refresh mode
    if args.refresh_token:
        refresh_token(threads, output_raw=args.output_token)
        return

    # Weekly analysis mode
    if args.analyze:
        state = StateManager(config.base_dir / "data")
        report = analyze_week(threads, state)
        create_github_issue(report)
        return

    # Replenishment mode
    if args.replenish is not None:
        if not config.gemini.api_key:
            logger.error("GEMINI_API_KEY is required for replenishment")
            sys.exit(1)

        state = StateManager(config.base_dir / "data")
        gemini = GeminiClient(
            api_key=config.gemini.api_key,
            model=config.gemini.model,
            max_output_tokens=config.gemini.max_output_tokens,
            brand_guidelines=config.brand_guidelines,
        )
        dedup = DuplicationChecker(threshold=config.content.similarity_threshold)
        content_mgr = ContentManager(
            schedule_file=config.base_dir / config.content.schedule_file,
            state=state,
        )
        seeds_file = args.seeds_file or (config.base_dir / "content" / "seeds.md")

        replenisher = PillarReplenisher(
            gemini=gemini,
            state=state,
            content_mgr=content_mgr,
            dedup=dedup,
            config=config.replenishment,
            pillar_schedule=config.content.pillar_schedule or {},
        )

        explicit_pillars = args.replenish if args.replenish else None
        results = replenisher.replenish(
            seeds_file=seeds_file,
            explicit_pillars=explicit_pillars,
        )

        if results:
            writer = ScheduleWriter(
                schedule_file=config.base_dir / config.content.schedule_file,
                seeds_file=seeds_file,
                base_dir=config.base_dir,
            )
            pr_url = writer.write_batch_to_branch(results, dry_run=dry_run)
            if pr_url:
                logger.info("PR created: %s", pr_url)
        else:
            logger.info("No posts generated — nothing to write")

        return

    if not config.gemini.api_key:
        logger.error("GEMINI_API_KEY is required")
        sys.exit(1)

    state = StateManager(config.base_dir / "data")
    gemini = GeminiClient(
        api_key=config.gemini.api_key,
        model=config.gemini.model,
        max_output_tokens=config.gemini.max_output_tokens,
        brand_guidelines=config.brand_guidelines,
    )
    dedup = DuplicationChecker(threshold=config.content.similarity_threshold)

    # Fetch tone examples for Gemini
    try:
        recent_posts = threads.get_user_posts(limit=10)
        gemini.set_tone_examples(recent_posts)
    except ThreadsAPIError:
        logger.warning("Could not fetch tone examples")

    # Sync manual activity
    sync_manual_activity(threads, state, run_id)

    # Collect engagement data (before other phases)
    if config.engagement.collection_enabled:
        tracker = EngagementTracker(threads, state)
        tracker.collect()

    # Load engagement-driven data for reply phase
    keyword_scores = None
    champion_usernames = None
    if config.engagement.keyword_weighting:
        engagement_tracker = EngagementTracker(threads, state)
        keyword_scores = engagement_tracker.get_keyword_scores()
    champion_usernames = state.get_champion_usernames()

    # Commit miner (optional)
    commit_miner = None
    if config.commit_miner.enabled:
        import os

        commit_miner = CommitMiner(
            repo=config.commit_miner.repo,
            days_lookback=config.commit_miner.days_lookback,
            excluded_paths=config.commit_miner.excluded_paths,
            access_token=os.environ.get("REPO_ACCESS_TOKEN", ""),
        )

    content_mgr = ContentManager(
        schedule_file=config.base_dir / config.content.schedule_file,
        state=state,
    )
    review_queue = ReviewQueue()

    # Execute phases
    if args.mode in ("full", "post-only", "dry-run"):
        post_phase(
            threads=threads,
            gemini=gemini,
            state=state,
            content_mgr=content_mgr,
            dedup=dedup,
            review_queue=review_queue,
            commit_miner=commit_miner,
            max_posts_per_day=config.content.max_posts_per_day,
            dry_run=dry_run,
            run_id=run_id,
            pillar_schedule=config.content.pillar_schedule or None,
        )

    # Threshold detection after post phase
    if args.mode in ("full", "post-only", "dry-run"):
        remaining = content_mgr.remaining_posts_by_pillar()
        threshold = config.replenishment.pillar_low_threshold
        all_pillars: set[str] = set()
        for day_pillars in (config.content.pillar_schedule or {}).values():
            all_pillars.update(day_pillars)
        for pillar in sorted(all_pillars):
            count = remaining.get(pillar, 0)
            if count < threshold:
                logger.warning(
                    "Pillar '%s' is low: %d posts remaining (threshold: %d)",
                    pillar,
                    count,
                    threshold,
                )

    if args.mode in ("full", "post-only", "dry-run") and config.quotes.enabled:
        quote_phase(
            threads=threads,
            gemini=gemini,
            state=state,
            dedup=dedup,
            keywords=config.reply.keywords,
            max_quotes_per_day=config.quotes.max_quotes_per_day,
            min_likes_to_quote=config.quotes.min_likes_to_quote,
            dry_run=dry_run,
            run_id=run_id,
        )

    if args.mode in ("full", "reply-only", "dry-run"):
        reply_phase(
            threads=threads,
            gemini=gemini,
            state=state,
            dedup=dedup,
            keywords=config.reply.keywords,
            max_replies_per_run=config.reply.max_replies_per_run,
            max_replies_per_day=config.reply.max_replies_per_day,
            min_follower_count=config.reply.min_follower_count,
            min_post_count=config.reply.min_post_count,
            dry_run=dry_run,
            run_id=run_id,
            keyword_scores=keyword_scores,
            champion_usernames=champion_usernames,
        )

    if args.mode in ("full", "reply-only", "dry-run") and config.conversations.enabled:
        conversation_phase(
            threads=threads,
            gemini=gemini,
            state=state,
            max_followups_per_day=config.conversations.max_followups_per_day,
            lookback_hours=config.conversations.lookback_hours,
            dry_run=dry_run,
        )

    logger.info("=== Run %s complete ===", run_id)


if __name__ == "__main__":
    main()
