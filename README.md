# Threads Autopilot

Automated Threads posting, AI-powered replies, and content generation — running entirely on GitHub Actions with zero infrastructure.

## What It Does

- **Scheduled posting**: Posts pre-written content from `content/schedule.md` on a configurable cadence
- **AI-powered replies**: Searches for relevant posts using your keywords, generates authentic replies via Gemini, and posts them automatically
- **AI content generation**: When your schedule runs out, generates new posts and queues them for review via GitHub Issues
- **Commit mining**: Optionally mines your project's git history to generate "build in public" posts
- **Manual post detection**: Syncs with your manual Threads activity to avoid over-posting
- **Deduplication**: TF-IDF cosine similarity prevents repetitive content

## Architecture

```
GitHub Actions (cron) → Python orchestrator
                         ├── Content Manager (schedule.md → post)
                         ├── Reply Engine (search → filter → AI reply → post)
                         ├── Post Generator (AI → GitHub Issue review queue)
                         └── State Manager (JSON files committed back to repo)
```

- **Runtime**: GitHub Actions cron jobs (3x/day weekdays, 1x weekends)
- **AI**: Google Gemini API for reply/post generation (free tier)
- **State**: JSON files in `data/` committed back to the repo
- **Review**: AI-generated original posts require approval via GitHub Issues

## Three Content Tiers

| Tier | Source | Approval |
|------|--------|----------|
| Pre-written | `content/schedule.md` | Auto-post |
| AI replies | Gemini-generated | Auto-post with guardrails |
| AI original posts | Gemini-generated | GitHub Issue review queue |

## Quick Start

1. Fork this repo
2. Follow [SETUP.md](SETUP.md) for Threads API credentials and GitHub Secrets
3. Customize `content/brand_guidelines.md` with your voice
4. Add your posts to `content/schedule.md`
5. Run `python -m src.main --mode dry-run` to verify
6. Enable GitHub Actions — you're live

## Configuration

Edit `config.yml` for non-secret settings:

```yaml
reply:
  keywords: ["your", "topics", "here"]
  max_replies_per_run: 5
  max_replies_per_day: 10

content:
  max_posts_per_day: 2
  similarity_threshold: 0.85
```

Secrets go in GitHub Actions Secrets (see [SETUP.md](SETUP.md)).

## Usage

```bash
# Full run (post + reply)
python -m src.main

# Post only
python -m src.main --mode post-only

# Reply only
python -m src.main --mode reply-only

# Dry run (no actual posting)
python -m src.main --mode dry-run

# Refresh Threads API token
python -m src.main --refresh-token
```

## Development

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run tests
pytest

# Lint
black --check src/ tests/
isort --check src/ tests/
flake8 src/ tests/
```

## License

MIT
