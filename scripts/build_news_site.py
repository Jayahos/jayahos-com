#!/usr/bin/env python3
"""Build jayahos.com/news/index.html and jayahos.com/news/feed.xml from content/news/*.json."""

import html
import json
import re
import sys
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT / "content" / "news"
NEWS_DIR = ROOT / "news"
INDEX_OUT = NEWS_DIR / "index.html"
FEED_OUT = NEWS_DIR / "feed.xml"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_url(url: str) -> str:
    if not isinstance(url, str):
        return ""
    url = url.strip()
    if not url or CONTROL_CHAR_RE.search(url) or "\\" in url or url.startswith("//"):
        return ""
    parsed = urlsplit(url)
    decoded_path = unquote(parsed.path)
    if (
        CONTROL_CHAR_RE.search(decoded_path)
        or "\\" in decoded_path
        or decoded_path.startswith("//")
        or ".." in decoded_path.split("/")
    ):
        return ""
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return url
    return ""


def validate_date(date_val) -> str:
    if not isinstance(date_val, str) or not DATE_RE.fullmatch(date_val):
        return ""
    try:
        datetime.strptime(date_val, "%Y-%m-%d")
    except ValueError:
        return ""
    return date_val


def load_days() -> list[dict]:
    if not CONTENT_DIR.exists():
        return []
    days = []
    for p in sorted(CONTENT_DIR.glob("*.json"), reverse=True):
        days.append(json.loads(p.read_text(encoding="utf-8")))
    return days


def render_index(days: list[dict]) -> str:
    sections_html = []
    for day in days:
        raw_date = validate_date(day.get("date", ""))
        if not raw_date:
            print(f"Warning: skipping news entry with invalid date: {day.get('date')!r}", file=sys.stderr)
            continue
        date_str = html.escape(raw_date, quote=True)
        title = html.escape(day.get("title", f"समाचार — {raw_date}"), quote=True)
        audio_url = sanitize_url(day.get("audio_url", ""))
        audio_block = (
            f'<div class="post-audio" style="margin: 14px 0 22px;">'
            f'<div style="font-size:0.85rem;font-weight:600;color:var(--muted);margin-bottom:6px;">सुन्नुहोस्</div>'
            f'<audio controls preload="metadata" style="width:100%;height:40px;"><source src="{html.escape(audio_url, quote=True)}" type="audio/mpeg"/></audio>'
            f'</div>'
            if audio_url
            else ""
        )
        sources_links = []
        for sec in day.get("sections", []):
            for item in sec.get("items", []):
                src = html.escape(item.get("source", ""), quote=True)
                raw_url = sanitize_url(item.get("url", ""))
                if src and raw_url:
                    url = html.escape(raw_url, quote=True)
                    sources_links.append(f'<a href="{url}" target="_blank" rel="noopener" style="font-size:0.84rem;color:var(--accent);text-decoration:none;">{src} ↗</a>')
        sources_html = (
            '<div style="margin-top:10px;font-size:0.84rem;color:var(--muted);line-height:1.8;">'
            '<strong>स्रोतहरू:</strong> ' + ' · '.join(sources_links) + '</div>'
            if sources_links
            else ""
        )
        sections_html.append(
            f'<section style="padding:22px 0;border-top:1px solid var(--border);">'
            f'<div style="font-size:0.85rem;color:var(--muted);margin-bottom:6px;">{date_str}</div>'
            f'<h2 style="margin:0 0 8px;font-size:1.25rem;">{title}</h2>'
            f'{audio_block}'
            f'{sources_html}'
            + '</section>'
        )

    body = "".join(sections_html) if sections_html else "<p>कुनै समाचार उपलब्ध छैन।</p>"
    return f"""<!DOCTYPE html>
<html lang="ne">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Jayahos News Today — जयहोस न्युज टुडे</title>
  <meta name="robots" content="noindex, nofollow" />
  <meta name="description" content="नर्थ क्यारोलाइना, अमेरिका, नेपाल, विज्ञान-प्रविधि, खेलकुद र बजार सारांश सहितको दैनिक समाचार अडियो बुलेटिन।" />
  <link rel="stylesheet" href="/assets/theme.css" />
  <script src="/assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    <header class="site-header">
      <a href="/" class="brand">JayaHos</a>
      <nav class="nav">
        <a href="/about.html">About</a>
        <a href="/writings/">Writings</a>
        <a href="/podcasts.html">Podcasts</a>
        <a href="/news/" class="active">News</a>
      </nav>
    </header>
    <main>
      <section class="hero" style="border-top:none;">
        <span class="badge">📰 Jayahos News Today</span>
        <h1>जयहोस न्युज टुडे</h1>
        <p>नर्थ क्यारोलाइना, अमेरिका, नेपाल, विज्ञान-प्रविधि, खेलकुद र बजार सारांशका प्रमुख समाचारहरूको मौलिक नेपाली सार र स्रोत लिंक।</p>
        <p style="margin-top:10px;font-size:0.88rem;"><a href="/news/feed.xml">Podcast RSS Feed ↗</a></p>
        <div style="margin-top:16px;padding:12px 16px;border:1px solid var(--border);border-radius:10px;background:var(--surface);font-size:0.85rem;color:var(--muted);line-height:1.6;">
          <strong>अस्वीकरण (Disclaimer):</strong> यस पृष्ठमा रहेका सबै समाचार सारांशहरू सम्बन्धित मूल समाचार स्रोतहरूबाट AI द्वारा स्वचालित रूपमा तयार पारिएका हुन्; यी साइट धनी (site owner) द्वारा सम्पादित वा लेखिएका मौलिक समाचार होइनन्। पूर्ण विवरणका लागि प्रत्येक समाचारको मूल स्रोत लिंक हेर्नुहोस्।
        </div>
      </section>
      {body}
    </main>
    <footer>
      <div>© 2026 Vijaya Acharya · <a href="/">JayaHos</a></div>
      <div>Daily News Briefing</div>
    </footer>
  </div>
</body>
</html>
"""


def render_feed(days: list[dict]) -> str:
    items = []
    for day in days:
        audio_url = sanitize_url(day.get("audio_url", ""))
        if not audio_url:
            continue
        date_str = validate_date(day.get("date", ""))
        if not date_str:
            print(f"Warning: skipping news feed entry with invalid date: {day.get('date')!r}", file=sys.stderr)
            continue
        title = html.escape(day.get("title", f"Jayahos News — {date_str}"), quote=True)
        link = f"https://jayahos.com/news/#{date_str}"
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
        pub_date = format_datetime(dt)
        try:
            length = max(0, int(day.get("audio_bytes") or 0))
        except (TypeError, ValueError):
            length = 0
        items.append(
            "    <item>\n"
            f"      <title>{title}</title>\n"
            f"      <link>{html.escape(link, quote=True)}</link>\n"
            f"      <guid isPermaLink=\"true\">{html.escape(link, quote=True)}</guid>\n"
            f"      <pubDate>{html.escape(pub_date, quote=True)}</pubDate>\n"
            f"      <description>{title}</description>\n"
            f"      <enclosure url=\"{html.escape(audio_url, quote=True)}\" length=\"{length}\" type=\"audio/mpeg\"/>\n"
            "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        '  <channel>\n'
        '    <title>Jayahos News Today</title>\n'
        '    <link>https://jayahos.com/news/</link>\n'
        '    <atom:link href="https://jayahos.com/news/feed.xml" rel="self" type="application/rss+xml"/>\n'
        '    <language>ne</language>\n'
        '    <description>नर्थ क्यारोलाइना, अमेरिका, नेपाल, विज्ञान-प्रविधि, खेलकुद र बजार सारांश सहितको दैनिक नेपाली अडियो बुलेटिन।</description>\n'
        '    <itunes:author>Vijaya Acharya</itunes:author>\n'
        '    <itunes:owner>\n'
        '      <itunes:name>Vijaya Acharya</itunes:name>\n'
        '      <itunes:email>contact@jayahos.com</itunes:email>\n'
        '    </itunes:owner>\n'
        '    <itunes:explicit>false</itunes:explicit>\n'
        '    <itunes:category text="News">\n'
        '      <itunes:category text="Daily News"/>\n'
        '    </itunes:category>\n'
        '    <itunes:image href="https://jayahos.com/assets/images/news-podcast-cover.png"/>\n'
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def main() -> None:
    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    days = load_days()
    INDEX_OUT.write_text(render_index(days), encoding="utf-8")
    FEED_OUT.write_text(render_feed(days), encoding="utf-8")
    print(f"Built: news/index.html ({len(days)} days) & news/feed.xml")


if __name__ == "__main__":
    main()
