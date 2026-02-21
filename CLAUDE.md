# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Threads Autopilot is an automated social media engagement system for Meta's Threads platform. It posts pre-written content on a schedule, generates AI replies to relevant discussions, and creates AI original posts routed through a GitHub Issues review queue. Runs entirely on GitHub Actions with state tracked in committed JSON files.

## Commands

```bash
# Run tests
pytest

# Run a single test file
pytest tests/test_bot_filter.py

# Run a single test
pytest tests/test_bot_filter.py::test_skips_own_posts

# Lint (all three must pass)
black --check src/ tests/
isort --check src/ tests/
flake8 src/ tests/

# Auto-format
black src/ tests/ && isort src/ tests/

# Run the bot (requires env vars from .env.example)
python -m src.main --mode full|post-only|reply-only|dry-run

# Refresh Threads token
python -m src.main --refresh-token
```

## Architecture

### Three-Tier Content System

1. **Pre-written (auto-post)**: `content/schedule.md` → parsed by `ContentManager` → posted with dedup check
2. **AI Replies (guardrailed)**: Keyword search → `BotFilter` → `GeminiClient.generate_reply()` → `DuplicationChecker` → post
3. **AI Original (human review)**: `CommitMiner` or prompt → `PostGenerator` → GitHub Issue with `pending` label → human approves → posted next run

### Orchestration Flow

`main.py` is the entry point. It runs two phases sequentially:
- **Post phase**: Check approved GitHub Issues → next scheduled post → AI generation (falls back in this order)
- **Reply phase**: Rotate through keywords, search Threads, filter bots, generate reply via Gemini, dedup check, post

### Key Components

| Module | Role |
|--------|------|
| `threads_client.py` | Threads API wrapper with retry/backoff (publish, reply, search, profile lookup, token refresh) |
| `gemini_client.py` | Google Gemini API wrapper; system prompts include brand guidelines + tone examples from recent posts |
| `state.py` | JSON-based persistence: `posting_history.json`, `reply_targets.json`, `schedule_cursor.json` |
| `content_manager.py` | Parses `schedule.md` (streams separated by `## Stream:` headers, posts by `---`), tracks cursor with SHA256 hash for edit detection |
| `duplication_checker.py` | Two-stage: exact match (normalized) then TF-IDF cosine similarity (threshold 0.85) |
| `reply_engine.py` | Full pipeline with per-run and daily budget tracking, keyword rotation via modulo on daily count |
| `bot_filter.py` | Cheapest checks first: own posts → already replied → followers → post count → bio length; caches profiles per run |
| `post_generator.py` | Tries commit-based post first, falls back to prompt-based; creates `pending_review` records |
| `commit_miner.py` | Clones repo (shallow), filters noise patterns (merge/bump/format/lint/fixup/WIP), deduplicates by 30-char prefix |
| `review_queue.py` | GitHub Issues API: creates issues with `post-review`+`pending` labels, queries `approved` label for ready posts |

### State Files (data/)

All state is in `data/` and auto-committed by the GitHub Actions workflow with `[skip ci]`. `reply_targets.json` auto-resets daily. `schedule_cursor.json` resets when the schedule hash changes (edits to `schedule.md`).

### Budget Controls

- Posts: max 2/day (`content.max_posts_per_day`)
- Replies: max 5/run, 10/day (`reply.max_replies_per_run`, `reply.max_replies_per_day`)
- Bot filter: min 100 followers, min 10 posts (`reply.min_follower_count`, `reply.min_post_count`)

## Code Style

- Python 3.12, line length 88 (Black), isort for imports, flake8 with `E203` ignored
- Dataclasses for config and state records (`config.py`, `state.py`)
- All external API calls go through `ThreadsClient` or `GeminiClient` — never call APIs directly
- Tests mock external services; fixtures in `tests/conftest.py` create temp data/content dirs

## Environment Variables

See `.env.example`. Required: `THREADS_ACCESS_TOKEN`, `THREADS_USER_ID`, `GEMINI_API_KEY`. Optional: `GITHUB_TOKEN` (review queue), `REPO_ACCESS_TOKEN` + `COMMIT_MINE_REPO` (commit mining).
