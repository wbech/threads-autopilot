"""Google Gemini API wrapper for reply/post generation and tone matching."""

import logging

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

REPLY_SYSTEM_PROMPT = """You are a social media reply assistant. \
Your job is to craft short, authentic replies to posts on Threads.

{brand_guidelines}

## Reply Guidelines
- Keep replies short and conversational — 1-3 sentences, \
100-200 characters ideal, max 300 characters
- Add value with a specific insight, personal experience, or thoughtful question
- Never include links or self-promotional content
- Never use hashtags
- Match the energy and tone of the original post
- If you can't add genuine value, respond with exactly "SKIP"
- Sound human — no corporate speak, no generic encouragement
- Don't start with "Great post!" or similar empty praise

## Tone Examples (from recent posts)
{tone_examples}"""

POST_SYSTEM_PROMPT = """You are a social media content creator. \
Your job is to write original posts for Threads.

{brand_guidelines}

## Post Guidelines
- Posts should be 100-500 characters (short and punchy performs best)
- Write in first person, conversational tone
- Each post should have one clear idea or takeaway
- Never use hashtags
- Vary post types: insights, questions, stories, tips, behind-the-scenes
- Sound human and authentic — not like marketing copy

## Recent posts (avoid repeating similar content)
{recent_posts}"""


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        max_output_tokens: int = 1024,
        brand_guidelines: str = "",
    ):
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.brand_guidelines = brand_guidelines
        self._tone_examples: str = ""

    def set_tone_examples(self, recent_posts: list[dict]) -> None:
        """Set tone examples from recent user posts."""
        examples = []
        for post in recent_posts[:5]:
            text = post.get("text", "")
            if text and not post.get("is_reply"):
                examples.append(f"- {text}")
        self._tone_examples = "\n".join(examples) if examples else "No examples yet."

    def _generate(self, system: str, user_prompt: str) -> str | None:
        """Send a request to the Gemini API and return the text response."""
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    max_output_tokens=self.max_output_tokens,
                ),
            )
            return response.text
        except Exception as e:
            logger.error("Gemini API error: %s", e)
            return None

    def generate_reply(self, target_post: dict, context: str = "") -> str | None:
        """Generate a reply to a target post.

        Returns the reply text, or None if the model returns SKIP.
        """
        target_text = target_post.get("text", "")
        target_username = target_post.get("username", "unknown")

        system = REPLY_SYSTEM_PROMPT.format(
            brand_guidelines=self.brand_guidelines or "No brand guidelines provided.",
            tone_examples=self._tone_examples or "No examples yet.",
        )

        user_prompt = f"""Reply to this post by @{target_username}:

"{target_text}"

{f"Additional context: {context}" if context else ""}

Write a short, genuine reply (100-200 chars ideal, max 300 chars):"""

        reply_text = self._generate(system, user_prompt)
        if not reply_text:
            return None

        reply_text = reply_text.strip()

        if reply_text == "SKIP":
            logger.info("Skipping reply to @%s — model returned SKIP", target_username)
            return None

        # Strip quotes if the model wrapped the reply
        if reply_text.startswith('"') and reply_text.endswith('"'):
            reply_text = reply_text[1:-1]

        # Hard cap at 500 chars (Threads limit)
        if len(reply_text) > 500:
            reply_text = reply_text[:497] + "..."

        return reply_text

    def generate_post(
        self, prompt: str, recent_post_texts: list[str] | None = None
    ) -> str | None:
        """Generate an original post.

        Args:
            prompt: Topic or direction for the post.
            recent_post_texts: Recent posts to avoid repetition.

        Returns the post text, or None on failure.
        """
        recent = ""
        if recent_post_texts:
            recent = "\n".join(f"- {t}" for t in recent_post_texts[:10])

        system = POST_SYSTEM_PROMPT.format(
            brand_guidelines=self.brand_guidelines or "No brand guidelines provided.",
            recent_posts=recent or "No recent posts.",
        )

        user_prompt = f"""Write an original Threads post about: {prompt}

Requirements:
- 100-500 characters
- One clear idea
- Conversational, first-person tone
- No hashtags or links

Post:"""

        post_text = self._generate(system, user_prompt)
        if not post_text:
            return None

        post_text = post_text.strip()

        # Strip quotes if wrapped
        if post_text.startswith('"') and post_text.endswith('"'):
            post_text = post_text[1:-1]

        # Hard cap at 500 chars
        if len(post_text) > 500:
            post_text = post_text[:497] + "..."

        return post_text

    def summarize_commits(self, commit_summaries: list[str]) -> str | None:
        """Turn commit summaries into a build-in-public post.

        Returns post text or None on failure.
        """
        system = f"""You create short, engaging "build in public" \
social media posts from development updates. Keep it high-level \
and interesting — never expose implementation details, variable \
names, algorithms, or file paths.

{self.brand_guidelines or ""}"""

        commits_text = "\n".join(f"- {s}" for s in commit_summaries)

        user_prompt = f"""Based on these recent development highlights:

{commits_text}

Write a short Threads post (100-500 chars) sharing what you've been building.
Make it conversational and interesting to non-technical people too.
No hashtags or links.

Post:"""

        text = self._generate(system, user_prompt)
        if not text:
            return None

        text = text.strip()
        if text.startswith('"') and text.endswith('"'):
            text = text[1:-1]
        if len(text) > 500:
            text = text[:497] + "..."
        return text
