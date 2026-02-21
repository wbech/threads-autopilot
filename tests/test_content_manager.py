"""Tests for content_manager.py."""

from src.content_manager import ContentManager


def _write_schedule(tmp_path, content):
    schedule = tmp_path / "schedule.md"
    schedule.write_text(content)
    return schedule


class TestScheduleParsing:
    def test_parses_simple_posts(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

First post content here.

---

Second post content here.

---

Third post content here.
""",
        )
        mgr = ContentManager(schedule, state)
        assert mgr.total_posts() == 3
        assert mgr.posts[0].stream == "Tips"
        assert mgr.posts[0].content == "First post content here."
        assert mgr.posts[1].content == "Second post content here."
        assert mgr.posts[2].content == "Third post content here."

    def test_parses_multiple_streams(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

Tip post.

---

## Stream: Build in Public

Build post.
""",
        )
        mgr = ContentManager(schedule, state)
        assert mgr.total_posts() == 2
        assert mgr.posts[0].stream == "Tips"
        assert mgr.posts[1].stream == "Build in Public"

    def test_skips_empty_sections(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

---

Actual post.

---

---
""",
        )
        mgr = ContentManager(schedule, state)
        assert mgr.total_posts() == 1
        assert mgr.posts[0].content == "Actual post."

    def test_handles_missing_file(self, state, tmp_path):
        missing = tmp_path / "nonexistent.md"
        mgr = ContentManager(missing, state)
        assert mgr.total_posts() == 0

    def test_posts_without_stream_header(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """Post without a stream header.

---

Another post.
""",
        )
        mgr = ContentManager(schedule, state)
        assert mgr.total_posts() == 2
        assert mgr.posts[0].stream == "General"


class TestCursorTracking:
    def test_next_scheduled_post_starts_at_zero(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

First.

---

Second.
""",
        )
        mgr = ContentManager(schedule, state)
        post = mgr.next_scheduled_post()
        assert post is not None
        assert post.index == 0
        assert post.content == "First."

    def test_advances_cursor(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

First.

---

Second.
""",
        )
        mgr = ContentManager(schedule, state)

        post = mgr.next_scheduled_post()
        mgr.mark_posted(post)

        post = mgr.next_scheduled_post()
        assert post is not None
        assert post.index == 1
        assert post.content == "Second."

    def test_returns_none_when_exhausted(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

Only post.
""",
        )
        mgr = ContentManager(schedule, state)
        post = mgr.next_scheduled_post()
        mgr.mark_posted(post)

        assert mgr.next_scheduled_post() is None

    def test_remaining_posts(self, state, tmp_path):
        schedule = _write_schedule(
            tmp_path,
            """## Stream: Tips

One.

---

Two.

---

Three.
""",
        )
        mgr = ContentManager(schedule, state)
        assert mgr.remaining_posts() == 3

        post = mgr.next_scheduled_post()
        mgr.mark_posted(post)
        assert mgr.remaining_posts() == 2
