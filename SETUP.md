# Setup Guide

Step-by-step instructions to get Threads Autopilot running.

## 1. Create a Meta/Threads App

1. Go to [Meta Developer Portal](https://developers.facebook.com/)
2. Create a new app (select "Other" use case, then "Business" type)
3. Add the **Threads API** product to your app
4. Under Threads API > Settings, add your Threads account as a tester
5. Accept the tester invite from your Threads account settings

## 2. Get Your Access Token

1. In Meta Developer Portal, go to Threads API > Permissions
2. Request these permissions: `threads_basic`, `threads_content_publish`, `threads_manage_replies`, `threads_read_replies`
3. Generate a short-lived token from the API Explorer
4. Exchange it for a long-lived token (60-day expiry):

```bash
curl -s "https://graph.threads.net/access_token?\
grant_type=th_exchange_token&\
client_secret=YOUR_APP_SECRET&\
access_token=YOUR_SHORT_LIVED_TOKEN"
```

5. Save the `access_token` from the response

## 3. Get Your Threads User ID

```bash
curl -s "https://graph.threads.net/v1.0/me?\
fields=id,username&\
access_token=YOUR_LONG_LIVED_TOKEN"
```

Save the `id` from the response.

## 4. Get a Google Gemini API Key

1. Go to [Google AI Studio](https://aistudio.google.com/)
2. Create an API key (free tier: 1,000 requests/day)

## 5. Create a GitHub PAT

1. Go to GitHub > Settings > Developer settings > Personal access tokens
2. Create a fine-grained token with `repo` scope for this repository
3. This allows GitHub Actions to push state file changes back

## 6. Configure GitHub Secrets

In your forked repo: Settings > Secrets and variables > Actions

Add these secrets:

| Secret | Value |
|--------|-------|
| `THREADS_ACCESS_TOKEN` | Your long-lived Threads token |
| `THREADS_USER_ID` | Your numeric Threads user ID |
| `GEMINI_API_KEY` | Your Google Gemini API key |
| `PAT_TOKEN` | Your GitHub PAT with repo scope |

Optional:

| Secret | Value |
|--------|-------|
| `REPO_ACCESS_TOKEN` | GitHub PAT for cloning private repos (commit mining) |

## 7. Customize Your Content

### Brand Guidelines

Edit `content/brand_guidelines.md`:
- Describe your brand voice and tone
- List topics you cover and avoid
- Add 3-5 example posts that capture your ideal style

### Post Schedule

Edit `content/schedule.md`:
- Add your pre-written posts organized by stream
- Separate posts with `---`
- Group related posts under `## Stream: Name` headers

### Config

Edit `config.yml`:
- Set your reply keywords (topics you want to engage with)
- Adjust reply limits and thresholds
- Enable commit mining if desired

## 8. Test with Dry Run

```bash
# Install dependencies
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Set env vars locally
export THREADS_ACCESS_TOKEN=your_token
export THREADS_USER_ID=your_id
export GEMINI_API_KEY=your_key

# Dry run — see what would happen without posting
python -m src.main --mode dry-run
```

## 9. Go Live

1. Push your customized content to the repo
2. Go to Actions tab and enable workflows
3. Manually trigger a run: Actions > Post and Reply > Run workflow
4. Select `post-only` mode for the first real run
5. Verify the post appears on your Threads profile
6. Switch to `full` mode for subsequent runs

## Token Refresh

Your Threads token expires every 60 days. The `token-refresh.yml`
workflow runs weekly and logs the new token. You need to manually
update the `THREADS_ACCESS_TOKEN` secret with the new value.

## Troubleshooting

- **No posts appearing**: Check Actions logs for errors. Verify
  your token hasn't expired.
- **Rate limited**: Threads allows 250 posts/24h and 500 search
  queries/7 days. Default settings stay well within limits.
- **Duplicate detection too aggressive**: Lower
  `content.similarity_threshold` in `config.yml` (default 0.85).
- **Replies too generic**: Improve `content/brand_guidelines.md`
  with more specific tone examples.
