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

REPLENISH_SYSTEM_PROMPT = """You are a social media content creator. \
Your job is to write a single original post for Threads in a specific \
content pillar and angle.

{brand_guidelines}

## Post Guidelines
- Posts should be 100-500 characters (short and punchy performs best)
- Write in first person, conversational tone
- Each post should have one clear idea or takeaway
- Never use hashtags
- Sound human and authentic — not like marketing copy

## Content Pillar: {pillar}
## Angle: {angle}

Write from this specific angle. Make it fresh and unique.

## Existing posts in this pillar (DO NOT repeat or closely paraphrase these)
{existing_posts}

## Recent posts across all pillars (avoid similar themes)
{recent_posts}

{seed_section}"""

SEED_CLASSIFY_PROMPT = """You are a content strategist. Given a set of \
seed material (articles, links, notes, ideas) and a list of content \
pillars, determine which pillars have relevant seed material that could \
inspire a post.

Return ONLY the pillar names that have relevant seeds, one per line. \
If no pillars match, return "NONE".

## Pillars
{pillars}

## Seed Material
{seeds}

Relevant pillars:"""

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

    def generate_thread_chain(
        self, prompt: str, recent_post_texts: list[str] | None = None
    ) -> list[str] | None:
        """Generate a thread chain of 3-5 posts on a topic.

        Returns list of post texts, or None on failure.
        """
        recent = ""
        if recent_post_texts:
            recent = "\n".join(f"- {t}" for t in recent_post_texts[:10])

        system = f"""You create multi-part thread chains for Threads. \
Each part should be 100-400 characters. The chain should tell a story \
or build an argument across 3-5 parts.

{self.brand_guidelines or ""}

## Rules
- Part 1 is the hook — make it compelling enough to keep reading
- Each part should stand alone but also connect to the next
- Last part should have a takeaway, question, or call to engage
- No hashtags or links
- Conversational, first-person tone

## Recent posts (avoid repetition)
{recent or "No recent posts."}"""

        user_prompt = f"""Write a thread chain (3-5 parts) about: {prompt}

Return each part on its own line, separated by ===

Example format:
Part 1 text here
===
Part 2 text here
===
Part 3 text here

Thread chain:"""

        result = self._generate(system, user_prompt)
        if not result:
            return None

        parts = [p.strip() for p in result.split("===") if p.strip()]
        if len(parts) < 2:
            logger.warning("Chain generation returned fewer than 2 parts")
            return None

        # Cap each part at 500 chars
        parts = [p[:497] + "..." if len(p) > 500 else p for p in parts]
        return parts

    def generate_followup(self, conversation_context: list[dict]) -> str | None:
        """Generate a follow-up reply in a conversation.

        Args:
            conversation_context: List of messages in the conversation,
                each with 'username' and 'text' keys.

        Returns the follow-up text, or None if we should not continue.
        """
        system = f"""You are continuing a conversation on Threads. \
Be shorter and more casual than a first reply. Ask a question, share \
a specific experience, or build on what they said.

{self.brand_guidelines or ""}

## Follow-up Guidelines
- Keep it very short: 50-150 characters ideal
- Sound natural — like a real conversation, not a first impression
- If the conversation has nowhere to go, respond with exactly "SKIP"
- Never repeat what you already said
- No hashtags or links"""

        context_text = "\n".join(
            f"@{msg['username']}: {msg['text']}" for msg in conversation_context
        )
        user_prompt = f"""Continue this conversation naturally:

{context_text}

Your follow-up (50-150 chars):"""

        reply = self._generate(system, user_prompt)
        if not reply:
            return None

        reply = reply.strip()
        if reply == "SKIP":
            return None

        if reply.startswith('"') and reply.endswith('"'):
            reply = reply[1:-1]

        if len(reply) > 500:
            reply = reply[:497] + "..."

        return reply

    def generate_quote_commentary(self, original_post: dict) -> str | None:
        """Generate commentary for a quote post.

        Returns commentary text, or None if we can't add value.
        """
        system = f"""You are writing commentary for a quote post on Threads. \
Add your perspective: agree and extend, share a related experience, \
or ask a thoughtful follow-up question. The goal is to add value, \
not just react.

{self.brand_guidelines or ""}

## Quote Post Guidelines
- 100-300 characters ideal
- Add genuine value — your own insight or experience
- Reference something specific from the original post
- If you can't add real value, respond with exactly "SKIP"
- No hashtags or links"""

        username = original_post.get("username", "someone")
        text = original_post.get("text", "")
        user_prompt = f"""Write commentary for this quote post by @{username}:

"{text}"

Your commentary (100-300 chars):"""

        reply = self._generate(system, user_prompt)
        if not reply:
            return None

        reply = reply.strip()
        if reply == "SKIP":
            return None

        if reply.startswith('"') and reply.endswith('"'):
            reply = reply[1:-1]

        if len(reply) > 500:
            reply = reply[:497] + "..."

        return reply

    def extract_topic_keywords(self, posts: list[str]) -> list[str]:
        """Extract potential keyword topics from successful posts.

        Returns a list of keyword phrases that could work for audience targeting.
        """
        system = """You analyze social media posts and extract keyword topics \
that could be used to find similar conversations. Focus on specific, \
niche terms rather than generic ones."""

        posts_text = "\n".join(f"- {p}" for p in posts[:10])
        user_prompt = f"""Analyze these successful posts and suggest 5 keyword \
phrases (2-3 words each) that could find similar conversations:

{posts_text}

Return one keyword phrase per line, nothing else:"""

        result = self._generate(system, user_prompt)
        if not result:
            return []

        keywords = [line.strip().strip("-").strip() for line in result.split("\n")]
        return [k for k in keywords if k and len(k.split()) <= 4]

    def generate_pillar_post(
        self,
        pillar: str,
        angle: str,
        existing_pillar_posts: list[str],
        recent_post_texts: list[str],
        seed_material: str = "",
    ) -> str | None:
        """Generate a single post for a content pillar with a specific angle.

        Returns post text, or None on failure.
        """
        existing = "\n".join(f"- {t}" for t in existing_pillar_posts) or "None yet."
        recent = (
            "\n".join(f"- {t}" for t in recent_post_texts[:10]) or "No recent posts."
        )

        seed_section = ""
        if seed_material:
            seed_section = (
                "## Seed Material (use if relevant to this pillar)\n" f"{seed_material}"
            )

        system = REPLENISH_SYSTEM_PROMPT.format(
            brand_guidelines=self.brand_guidelines or "No brand guidelines provided.",
            pillar=pillar,
            angle=angle,
            existing_posts=existing,
            recent_posts=recent,
            seed_section=seed_section,
        )

        user_prompt = f"""Write one original Threads post for the \
"{pillar}" pillar using the "{angle}" angle.

Requirements:
- 100-500 characters
- One clear idea
- Conversational, first-person tone
- No hashtags or links
- Must be distinct from all existing posts listed above

Post:"""

        post_text = self._generate(system, user_prompt)
        if not post_text:
            return None

        post_text = post_text.strip()
        if post_text.startswith('"') and post_text.endswith('"'):
            post_text = post_text[1:-1]
        if len(post_text) > 500:
            post_text = post_text[:497] + "..."

        return post_text

    def classify_seeds_by_pillar(self, seeds: str, pillars: list[str]) -> list[str]:
        """Ask Gemini which pillars have relevant seed material.

        Returns list of pillar names that match.
        """
        if not seeds.strip():
            return []

        system = SEED_CLASSIFY_PROMPT.format(
            pillars="\n".join(f"- {p}" for p in pillars),
            seeds=seeds,
        )

        result = self._generate(system, "Which pillars match the seed material?")
        if not result:
            return []

        result = result.strip()
        if result.upper() == "NONE":
            return []

        matched = []
        for line in result.split("\n"):
            name = line.strip().strip("-").strip()
            if name in pillars:
                matched.append(name)
        return matched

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
