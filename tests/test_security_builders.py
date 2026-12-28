import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_news_site
import build_writings


class TestWritingsSecurity(unittest.TestCase):
    def test_validate_slug_accepts_valid(self):
        self.assertEqual(build_writings.validate_slug("hello-world-2026"), "hello-world-2026")

    def test_validate_slug_rejects_invalid(self):
        for bad in ("", "Hello", "a_b", "a/b", "../evil", "slug?x=1", None, 123):
            with self.assertRaises(ValueError):
                build_writings.validate_slug(bad)

    def test_validate_slug_rejects_symlink_outside_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            writings_dir = tmp_path / "writings"
            posts_src = writings_dir / "posts"
            outside_dir = tmp_path / "outside"
            writings_dir.mkdir()
            posts_src.mkdir()
            outside_dir.mkdir()
            outside_md = outside_dir / "secret.md"
            outside_md.write_text("secret", encoding="utf-8")

            # Symlinked slug directory escaping WRITINGS_DIR
            (writings_dir / "escape-dir").symlink_to(outside_dir)
            with mock.patch.object(build_writings, "WRITINGS_DIR", writings_dir), mock.patch.object(
                build_writings, "POSTS_SRC", posts_src
            ):
                with self.assertRaises(ValueError):
                    build_writings.validate_slug("escape-dir")

            # Symlinked markdown file escaping POSTS_SRC
            (posts_src / "escape-md.md").symlink_to(outside_md)
            with mock.patch.object(build_writings, "WRITINGS_DIR", writings_dir), mock.patch.object(
                build_writings, "POSTS_SRC", posts_src
            ):
                with self.assertRaises(ValueError):
                    build_writings.validate_slug("escape-md")

    def test_sanitize_url_writings(self):
        self.assertEqual(
            build_writings.sanitize_url("https://example.com/a?x=1&y=2"),
            "https://example.com/a?x=1&y=2",
        )
        self.assertEqual(
            build_writings.sanitize_url("/assets/audio/ma%20bhageko%20din.m4a", allow_root_relative=True),
            "/assets/audio/ma%20bhageko%20din.m4a",
        )
        self.assertEqual(
            build_writings.sanitize_url("/assets/audio/test.m4a", allow_root_relative=False),
            "",
        )
        for bad in (
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)",
            "file:///etc/passwd",
            "//evil.com/payload.js",
            "///evil.com/payload.js",
            "/writings/../secret",
            "/writings/%2e%2e/secret",
            "/%2f/evil.com",
            "https://example.com/a\nb",
            "https://example.com/a\\b",
        ):
            self.assertEqual(build_writings.sanitize_url(bad, allow_root_relative=True), "", msg=bad)

    def test_md_inline_token_ordering_and_escaping(self):
        md = (
            'See [query & _underscores_ *stars*](https://example.com/path_1*2*?a=1&b=2) '
            'and ![alt "pic"](/assets/img%20one_2.png?w=100&h=200) '
            'and [bad](javascript:alert(1)) '
            'and ![badimg](data:image/svg+xml,<svg/>) '
            'and <script>alert(1)</script>'
        )
        rendered = build_writings.md_to_html(md)
        self.assertIn(
            '<a href="https://example.com/path_1*2*?a=1&amp;b=2" target="_blank" rel="noopener">query &amp; _underscores_ <em>stars</em></a>',
            rendered,
        )
        # Ensure &amp; was NOT double-escaped to &amp;amp;
        self.assertNotIn("&amp;amp;", rendered)
        # Ensure URL underscores/stars were NOT converted to <em>
        self.assertIn('href="https://example.com/path_1*2*?a=1&amp;b=2"', rendered)
        self.assertIn(
            '<img src="/assets/img%20one_2.png?w=100&amp;h=200" alt="alt &quot;pic&quot;" loading="lazy" />',
            rendered,
        )
        self.assertNotIn("javascript:", rendered)
        self.assertNotIn("data:image/svg+xml", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)

    def test_render_post_html_ld_json_and_audio_escaping(self):
        post = {
            "slug": "test-post",
            "title": 'Title </script><script>alert(1)</script> & "more"',
            "description": "Desc <tag> & 'quote'",
            "category": "Essays",
            "language": "English",
            "date": "2026-12-27",
            "readingTime": "2 min read",
            "author": "Vijaya Acharya",
            "audio": "javascript:alert(1)",
        }
        html_out = build_writings.render_post_html(post, "<p>Body</p>")
        self.assertNotIn("</script><script>alert(1)</script>", html_out)
        self.assertIn("\\u003c/script\\u003e\\u003cscript\\u003e", html_out)
        self.assertIn("\\u0026", html_out)
        self.assertNotIn("javascript:alert(1)", html_out)
        self.assertNotIn("<audio", html_out)

        post_safe_audio = dict(post, audio="https://cdn.example.com/ep.m4a?a=1&b=2")
        html_out2 = build_writings.render_post_html(post_safe_audio, "<p>Body</p>")
        self.assertIn('<source src="https://cdn.example.com/ep.m4a?a=1&amp;b=2" type="audio/mp4" />', html_out2)

    def test_build_podcast_rss_external_audio_and_symlink_containment(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = tmp_path / "repo"
            writings = root / "writings"
            posts_src = writings / "posts"
            outside = tmp_path / "outside"
            root.mkdir()
            writings.mkdir()
            posts_src.mkdir()
            outside.mkdir()
            (posts_src / "ext-ep.md").write_text("Hello world.", encoding="utf-8")
            podcast_xml = root / "podcast.xml"

            posts = [
                {
                    "slug": "ext-ep",
                    "title": 'Ep <1> & "Two"',
                    "description": "Summary & <details>",
                    "date": "2026-12-27",
                    "audio": "https://cdn.example.com/ep.m4a?token=1&fmt=m4a",
                },
                {
                    "slug": "bad-audio",
                    "title": "Bad",
                    "date": "2026-12-27",
                    "audio": "javascript:alert(1)",
                },
            ]
            with mock.patch.object(build_writings, "ROOT", root), mock.patch.object(
                build_writings, "WRITINGS_DIR", writings
            ), mock.patch.object(build_writings, "POSTS_SRC", posts_src), mock.patch.object(
                build_writings, "PODCAST_PATH", podcast_xml
            ):
                count = build_writings.build_podcast_rss(posts)
                self.assertEqual(count, 1)
                rss = podcast_xml.read_text(encoding="utf-8")
                self.assertIn(
                    'url="https://cdn.example.com/ep.m4a?token=1&amp;fmt=m4a" length="0"',
                    rss,
                )
                self.assertIn("<title>Ep &lt;1&gt; &amp; &quot;Two&quot;</title>", rss)
                self.assertNotIn("javascript:", rss)

                # Symlinked local audio outside ROOT must fail closed
                outside_audio = outside / "secret.m4a"
                outside_audio.write_bytes(b"secret")
                assets_audio = root / "assets" / "audio"
                assets_audio.mkdir(parents=True)
                (assets_audio / "evil.m4a").symlink_to(outside_audio)
                (posts_src / "evil-ep.md").write_text("Hi.", encoding="utf-8")
                with self.assertRaises(ValueError):
                    build_writings.build_podcast_rss(
                        [
                            {
                                "slug": "evil-ep",
                                "title": "Evil",
                                "date": "2026-12-27",
                                "audio": "/assets/audio/evil.m4a",
                            }
                        ]
                    )


class TestNewsSiteSecurity(unittest.TestCase):
    def test_sanitize_url_news(self):
        self.assertEqual(
            build_news_site.sanitize_url("https://theacc.com/boxscore.aspx?id=1&path=mbball"),
            "https://theacc.com/boxscore.aspx?id=1&path=mbball",
        )
        for bad in (
            "",
            "/relative/path",
            "//evil.com/x.mp3",
            "javascript:alert(1)",
            "data:text/html,hi",
            "https://example.com/../x",
            "https://example.com/%2e%2e/x",
            "https://example.com/a\nb",
            "https://example.com/a\\b",
        ):
            self.assertEqual(build_news_site.sanitize_url(bad), "", msg=bad)

    def test_render_index_and_feed_hardening(self):
        days = [
            {
                "date": "2026-12-27",
                "title": 'News <script> & "Quote"',
                "audio_url": "javascript:alert(1)",
                "audio_bytes": -50,
                "sections": [
                    {
                        "name": "World",
                        "items": [
                            {
                                "source": "BadSrc",
                                "url": "javascript:alert(2)",
                            },
                            {
                                "source": "Good&Src",
                                "url": "https://example.com/news?a=1&b=2",
                            },
                        ],
                    }
                ],
            },
            {
                "date": "2026-99-99",
                "title": "Invalid Date",
                "audio_url": "https://example.com/ok.mp3",
                "audio_bytes": 100,
                "sections": [],
            },
            {
                "date": "2026-12-26",
                "title": "Valid Audio",
                "audio_url": "https://example.com/audio.mp3?v=1&t=2",
                "audio_bytes": "not-a-number",
                "sections": [],
            },
        ]

        index_html = build_news_site.render_index(days)
        self.assertNotIn("javascript:", index_html)
        self.assertNotIn("BadSrc", index_html)
        self.assertNotIn("2026-99-99", index_html)
        self.assertIn("News &lt;script&gt; &amp; &quot;Quote&quot;", index_html)
        self.assertIn('href="https://example.com/news?a=1&amp;b=2"', index_html)
        self.assertIn("Good&amp;Src", index_html)
        self.assertIn('<source src="https://example.com/audio.mp3?v=1&amp;t=2" type="audio/mpeg"/>', index_html)

        feed_xml = build_news_site.render_feed(days)
        self.assertNotIn("javascript:", feed_xml)
        self.assertNotIn("2026-99-99", feed_xml)
        self.assertIn('url="https://example.com/audio.mp3?v=1&amp;t=2" length="0"', feed_xml)


if __name__ == "__main__":
    unittest.main()
