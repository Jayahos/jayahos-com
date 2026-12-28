#!/usr/bin/env python3
"""
Static site generator for jayahos.com/writings/.
Reads writings/posts.json and writings/posts/<slug>.md, generates:
  - writings/<slug>/index.html (with SEO, Open Graph, JSON-LD, and full layout)
  - sitemap.xml at repository root
Zero external dependencies (Python 3 stdlib only).
"""

import html
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
WRITINGS_DIR = ROOT / "writings"
POSTS_JSON = WRITINGS_DIR / "posts.json"
POSTS_SRC = WRITINGS_DIR / "posts"
SITEMAP_PATH = ROOT / "sitemap.xml"
PODCAST_PATH = ROOT / "podcast.xml"

BASE_URL = "https://jayahos.com"
SLUG_RE = re.compile(r"^[a-z0-9-]+$")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise ValueError(f"Invalid post slug: {slug!r}")
    writings_root = WRITINGS_DIR.resolve()
    posts_root = POSTS_SRC.resolve()
    if not (WRITINGS_DIR / slug).resolve().is_relative_to(writings_root):
        raise ValueError(f"Slug escapes writings directory: {slug!r}")
    if not (POSTS_SRC / f"{slug}.md").resolve().is_relative_to(posts_root):
        raise ValueError(f"Slug escapes posts source directory: {slug!r}")
    return slug


def sanitize_url(url: str, *, allow_root_relative: bool = False) -> str:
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
    scheme = parsed.scheme.lower()
    if scheme in ("http", "https") and parsed.netloc:
        return url
    if (
        allow_root_relative
        and not scheme
        and not parsed.netloc
        and parsed.path.startswith("/")
        and not parsed.path.startswith("//")
    ):
        return url
    return ""


def strip_md_markers(s: str) -> str:
    return re.sub(r"[*_`#]", "", s).strip()


def to_nepali_digits(s: str) -> str:
    trans = str.maketrans("0123456789", "०१२३४५६७८९")
    return s.translate(trans)


def md_to_html(md: str, title: str = "", subtitle: str = "") -> str:
    lines = md.replace("\r\n", "\n").split("\n")

    # Strip leading duplicate title / subtitle if they match metadata
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx < len(lines) and title and strip_md_markers(lines[idx]) == strip_md_markers(title):
        idx += 1
        while idx < len(lines) and not lines[idx].strip():
            idx += 1
        if idx < len(lines) and subtitle and strip_md_markers(lines[idx]) == strip_md_markers(subtitle):
            idx += 1
    lines = lines[idx:]

    out = []
    in_list = False
    list_tag = "ul"

    def inline(s: str) -> str:
        tokens: list[str] = []
        nonce = 0
        prefix = "@@MDTOK"
        while prefix in s:
            nonce += 1
            prefix = f"@@MDTOK{nonce}_"

        def _alloc(rendered: str) -> str:
            key = f"{prefix}{len(tokens)}@@"
            tokens.append(rendered)
            return key

        def _format_label(label: str) -> str:
            escaped_label = html.escape(label, quote=True)
            escaped_label = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped_label)
            escaped_label = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped_label)
            return escaped_label

        def _replace_img(m: re.Match) -> str:
            alt, raw_url = m.group(1), m.group(2)
            safe = sanitize_url(raw_url.strip(), allow_root_relative=True)
            escaped_alt = html.escape(alt, quote=True)
            if safe:
                escaped_url = html.escape(safe, quote=True)
                return _alloc(f'<img src="{escaped_url}" alt="{escaped_alt}" loading="lazy" />')
            return _alloc(escaped_alt)

        def _replace_link(m: re.Match) -> str:
            label, raw_url = m.group(1), m.group(2)
            safe = sanitize_url(raw_url.strip(), allow_root_relative=True)
            formatted_label = _format_label(label)
            if safe:
                escaped_url = html.escape(safe, quote=True)
                return _alloc(f'<a href="{escaped_url}" target="_blank" rel="noopener">{formatted_label}</a>')
            return _alloc(formatted_label)

        s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _replace_img, s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _replace_link, s)
        s = html.escape(s, quote=True)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
        for idx in range(len(tokens) - 1, -1, -1):
            s = s.replace(f"{prefix}{idx}@@", tokens[idx])
        return s

    for raw in lines:
        line = raw.strip()
        if not line:
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            continue
        if re.match(r"^!\[[^\]]*\]\([^)]+\)$", line):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f'<figure class="prose-figure">{inline(line)}</figure>')
        elif line == "---":
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append("<hr />")
        elif line.startswith("#### "):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<h4>{inline(line[5:])}</h4>")
        elif line.startswith("### "):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("## "):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<h2>{inline(line[2:])}</h2>")
        elif line.startswith("> "):
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<blockquote>{inline(line[2:])}</blockquote>")
        elif line.startswith("- ") or line.startswith("* "):
            if not in_list or list_tag != "ul":
                if in_list:
                    out.append(f"</{list_tag}>")
                list_tag = "ul"
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line[2:])}</li>")
        elif re.match(r"^\d+\.\s+", line):
            if not in_list or list_tag != "ol":
                if in_list:
                    out.append(f"</{list_tag}>")
                list_tag = "ol"
                out.append("<ol>")
                in_list = True
            out.append(f"<li>{inline(re.sub(r"^\d+\.\s+", "", line))}</li>")
        else:
            if in_list:
                out.append(f"</{list_tag}>")
                in_list = False
            out.append(f"<p>{inline(line)}</p>")

    if in_list:
        out.append(f"</{list_tag}>")
    return "\n        ".join(out)


def render_post_html(post: dict, body_html: str) -> str:
    slug = validate_slug(post["slug"])
    title = html.escape(post["title"], quote=True)
    subtitle = html.escape(post.get("subtitle", ""), quote=True)
    desc = html.escape(post.get("description", ""), quote=True)
    category = html.escape(post.get("category", "Essays"), quote=True)
    language = html.escape(post.get("language", "English"), quote=True)
    date = html.escape(post.get("date", ""), quote=True)
    reading_time = html.escape(post.get("readingTime", ""), quote=True)
    author = html.escape(post.get("author", "Vijaya Acharya"), quote=True)
    url = f"{BASE_URL}/writings/{slug}/"
    escaped_url = html.escape(url, quote=True)
    lang_code = "ne" if "नेपाली" in post.get("language", "") else "en"
    if lang_code == "ne":
        mins = re.search(r"(\d+)", reading_time)
        if mins:
            reading_time = f"{to_nepali_digits(mins.group(1))} मिनेटको पठन"
        author_line = f"लेखक: {author}"
    else:
        author_line = f"By {author}" 

    ld_json = (
        json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Article",
                "headline": post["title"],
                "description": post.get("description", ""),
                "author": {"@type": "Person", "name": post.get("author", "Vijaya Acharya")},
                "datePublished": post.get("date", ""),
                "inLanguage": lang_code,
                "mainEntityOfPage": url,
                "url": url,
            },
            ensure_ascii=False,
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

    subtitle_html = f'<p class="post-subtitle">{subtitle}</p>' if subtitle else ""
    audio_src = sanitize_url(post.get("audio", ""), allow_root_relative=True)
    audio_html = (
        f'<div class="post-audio">\n'
        f'          <div class="post-audio-label">सुन्नुहोस्</div>\n'
        f'          <audio controls preload="metadata">\n'
        f'            <source src="{html.escape(audio_src, quote=True)}" type="audio/mp4" />\n'
        f'          </audio>\n'
        f'        </div>'
        if audio_src
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{lang_code}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — jayahos.com</title>
  <meta name="description" content="{desc}" />
  <link rel="canonical" href="{escaped_url}" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{desc}" />
  <meta property="og:type" content="article" />
  <meta property="og:url" content="{escaped_url}" />
  <meta property="og:image" content="https://jayahos.com/og-image.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title}" />
  <meta name="twitter:description" content="{desc}" />
  <meta name="twitter:image" content="https://jayahos.com/og-image.png" />
  <script type="application/ld+json">{ld_json}</script>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Playfair+Display:ital,wght@0,600;1,500&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg: #0b0e14;
      --surface: #131822;
      --surface-hover: #1a2130;
      --border: rgba(255, 255, 255, 0.08);
      --text: #e6edf3;
      --muted: #8b949e;
      --accent: #d4a373;
      --accent-soft: rgba(212, 163, 115, 0.12);
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: var(--bg);
      color: var(--text);
      line-height: 1.8;
      -webkit-font-smoothing: antialiased;
    }}
    .container {{ max-width: 920px; margin: 0 auto; padding: 0 24px; }}
    header {{
      padding: 28px 0;
      border-bottom: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 16px;
    }}
    .brand {{ font-weight: 600; font-size: 1.05rem; color: var(--text); text-decoration: none; }}
    nav {{ display: flex; gap: 24px; flex-wrap: wrap; }}
    nav a {{ color: var(--muted); text-decoration: none; font-size: 0.92rem; transition: color 0.2s ease; }}
    nav a:hover, nav a.active {{ color: var(--text); font-weight: 500; }}
    .menu-toggle {{
      display: none;
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text);
      width: 40px;
      height: 40px;
      border-radius: 10px;
      font-size: 1.25rem;
      line-height: 1;
      cursor: pointer;
      align-items: center;
      justify-content: center;
    }}
    @media (max-width: 768px) {{
      header {{ position: relative; }}
      .menu-toggle {{ display: inline-flex; }}
      nav {{
        display: none;
        width: 100%;
        flex-direction: column;
        gap: 6px;
        padding-top: 16px;
        margin-top: 8px;
        border-top: 1px solid var(--border);
      }}
      nav.open {{ display: flex; }}
      nav a {{ display: block; padding: 10px 12px; border-radius: 10px; font-size: 1rem; }}
      nav a.nav-highlight {{ background: var(--accent-soft); color: var(--accent); font-weight: 600; margin-top: 4px; }}
    }}
    .reader {{ max-width: 680px; margin: 0 auto; padding: 56px 0 72px; }}
    .back-link {{ display: inline-block; color: var(--muted); text-decoration: none; font-size: 0.9rem; margin-bottom: 28px; }}
    .back-link:hover {{ color: var(--accent); }}
    .post-meta {{ display: flex; gap: 12px; flex-wrap: wrap; font-size: 0.85rem; color: var(--muted); margin-bottom: 14px; align-items: center; }}
    .post-cat {{ color: var(--accent); font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; font-size: 0.78rem; }}
    .post-title {{ font-family: 'Playfair Display', Georgia, serif; font-size: clamp(2rem, 4.5vw, 2.75rem); font-weight: 600; line-height: 1.22; margin-bottom: 12px; }}
    .post-subtitle {{ font-size: 1.15rem; color: var(--muted); margin-bottom: 20px; line-height: 1.5; }}
    .post-author {{ font-size: 0.92rem; color: var(--muted); padding-bottom: 28px; border-bottom: 1px solid var(--border); margin-bottom: 36px; }}
    .post-audio {{ margin: -12px 0 32px; padding: 14px 16px; border: 1px solid var(--border); border-radius: 12px; background: var(--surface, rgba(128, 128, 128, 0.05)); }}
    .post-audio-label {{ font-size: 0.88rem; font-weight: 600; color: var(--muted); margin-bottom: 8px; }}
    .post-audio audio {{ width: 100%; height: 40px; display: block; }}
    .prose {{ font-size: 1.06rem; line-height: 1.85; color: var(--text); }}
    .prose h2 {{ font-family: 'Playfair Display', Georgia, serif; font-size: 1.55rem; margin: 36px 0 14px; color: var(--text); }}
    .prose h3 {{ font-size: 1.2rem; margin: 28px 0 12px; color: var(--text); }}
    .prose p {{ margin-bottom: 22px; }}
    .prose blockquote {{ border-left: 3px solid var(--accent); padding: 12px 20px; margin: 26px 0; background: var(--surface); border-radius: 0 10px 10px 0; font-style: italic; color: var(--text); }}
    .prose ul, .prose ol {{ margin: 0 0 22px 24px; }}
    .prose li {{ margin-bottom: 8px; }}
    .prose a {{ color: var(--accent); text-decoration: underline; }}
    .prose hr {{ border: none; border-top: 1px solid var(--border); margin: 36px 0; }}
    .prose-figure {{ margin: 28px 0; }}
    .prose img {{ width: 100%; height: auto; display: block; border-radius: 12px; border: 1px solid var(--border); }}
    .share-bar {{ margin-top: 48px; padding-top: 28px; border-top: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px; }}
    .btn-copy {{ background: var(--surface); border: 1px solid var(--border); color: var(--text); padding: 10px 18px; border-radius: 10px; font-size: 0.9rem; cursor: pointer; }}
    .btn-copy:hover {{ border-color: var(--accent); background: var(--surface-hover); }}
    footer {{ padding: 40px 0 60px; border-top: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; color: var(--muted); font-size: 0.88rem; }}
    footer a {{ color: var(--text); text-decoration: none; }}
    footer a:hover {{ color: var(--accent); }}

    .jayahos-brand {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--text);
      -webkit-tap-highlight-color: transparent;
    }}
    .jayahos-mark {{
      width: 34px;
      height: 34px;
      transition: transform 0.25s ease, filter 0.25s ease;
    }}
    .jayahos-wordmark {{
      font-family: 'Playfair Display', Georgia, serif;
      font-size: 1.25rem;
      font-weight: 600;
      letter-spacing: -0.02em;
      color: var(--text);
      transition: color 0.25s ease;
    }}
    .jh-stroke {{
      stroke-dasharray: 120;
      stroke-dashoffset: 120;
      animation: jhDraw 0.9s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .jh-dot {{
      opacity: 0;
      animation: jhFade 0.4s ease 0.55s forwards;
    }}
    @keyframes jhDraw {{
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes jhFade {{
      to {{ opacity: 1; }}
    }}
    .jayahos-brand:hover .jayahos-mark,
    .jayahos-brand:active .jayahos-mark {{
      transform: scale(1.06);
      filter: drop-shadow(0 0 8px rgba(212, 163, 115, 0.45));
    }}
    .jayahos-brand:hover .jayahos-wordmark {{
      color: var(--accent);
    }}
    @media (prefers-reduced-motion: reduce) {{
      .jh-stroke {{ animation: none; stroke-dashoffset: 0; }}
      .jh-dot {{ animation: none; opacity: 1; }}
      .jayahos-mark {{ transition: none; }}
    }}
  </style>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="stylesheet" href="/assets/theme.css" />
  <script src="/assets/theme.js"></script>
</head>
<body>
  <div class="container">
    <header>
      <a href="https://jayahos.com/" class="jayahos-brand" aria-label="JayaHos Home">
        <svg class="jayahos-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <rect x="2" y="2" width="60" height="60" rx="14" fill="#1d1e20" stroke="#dda15e" stroke-opacity="0.35" stroke-width="1.5"/>
          <circle cx="32" cy="24" r="9.5" fill="#dda15e"/>
          <path d="M9 40 L20 27 L25 32 L32 20 L40 31 L44 26 L55 40 Z" fill="#1d1e20"/>
          <path d="M9 40 L20 27 L25 32 L32 20 L40 31 L44 26 L55 40" stroke="#f4f1ea" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M20 27 L22 33 L25 38 M32 20 L30 28 L34 34 L31 39 M44 26 L42 32 L46 37" stroke="#f4f1ea" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="0.8"/>
          <path d="M12 41 Q22 39 32 41 Q42 39 52 41" stroke="#f4f1ea" stroke-width="1.4" stroke-linecap="round" stroke-opacity="0.85"/>
          <path d="M30 42 C25 45 38 47 26 52 C22 53.5 19 54 17 55" stroke="#f4f1ea" stroke-width="1.6" stroke-linecap="round"/>
          <path d="M34 42 C30 45 43 47 35 52 C32 53.5 29 54 27 55" stroke="#f4f1ea" stroke-width="1.6" stroke-linecap="round" stroke-opacity="0.9"/>
        </svg>
        <span class="jayahos-wordmark">JayaHos</span>
      </a>
      <div class="header-actions">
        <button class="theme-toggle" id="theme-toggle" type="button" aria-label="Toggle color theme" onclick="toggleTheme()">☀️</button>
        <button class="menu-toggle" id="menu-toggle" aria-label="Toggle menu" aria-expanded="false" onclick="toggleMenu()">☰</button>
      </div>
      <nav id="main-nav">
        <a href="/about.html">About</a>
        <a href="/books.html">Books</a>
        <a href="/movies.html">Movies</a>
        <a href="/music.html">Music</a>
        <a href="/podcasts.html">Podcasts</a>
        <a href="/writings/" class="active">Writings</a>
        <a href="https://vijayaacharya.com/" target="_blank" rel="noopener" class="nav-highlight">Professional Portfolio ↗</a>
      </nav>
    </header>

    <main class="reader">
      <a href="/writings/" class="back-link">← Back to Writings</a>
      <article>
        <div class="post-meta">
          <span class="post-cat">{category}</span>
          <span>·</span>
          <span>{language}</span>
          <span>·</span>
          <time datetime="{date}">{date}</time>
          <span>·</span>
          <span>{reading_time}</span>
        </div>
        <h1 class="post-title">{title}</h1>
        {subtitle_html}
        <div class="post-author">{author_line}</div>
        {audio_html}
        <div class="prose">
        {body_html}
        </div>
        <div class="share-bar">
          <a href="/writings/" class="back-link" style="margin-bottom: 0;">← Back to Writings</a>
          <button id="copy-btn" class="btn-copy" onclick="copyLink()">Copy Article Link</button>
        </div>
      </article>
    </main>

    <footer>
      <div>© 2026 Vijaya Acharya · <a href="/writings/">← Back to Writings</a></div>
      <div>Built with clarity &amp; purpose.</div>
    </footer>
  </div>

  <script>
    function toggleMenu() {{
      const nav = document.getElementById("main-nav");
      const btn = document.getElementById("menu-toggle");
      const isOpen = nav.classList.toggle("open");
      btn.textContent = isOpen ? "×" : "☰";
      btn.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }}
    function copyLink() {{
      navigator.clipboard.writeText(window.location.href).then(() => {{
        const btn = document.getElementById("copy-btn");
        if (btn) {{
          btn.textContent = "Link Copied ✓";
          setTimeout(() => {{ btn.textContent = "Copy Article Link"; }}, 2000);
        }}
      }});
    }}
  </script>
</body>
</html>
"""


def build_sitemap(posts: list) -> None:
    urls = [
        f"{BASE_URL}/",
        f"{BASE_URL}/about.html",
        f"{BASE_URL}/books.html",
        f"{BASE_URL}/movies.html",
        f"{BASE_URL}/music.html",
        f"{BASE_URL}/podcasts.html",
        f"{BASE_URL}/writings/",
    ]
    for p in posts:
        slug = validate_slug(p["slug"])
        urls.append(f"{BASE_URL}/writings/{slug}/")

    items = "\n".join(f"  <url><loc>{html.escape(u, quote=True)}</loc></url>" for u in urls)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{items}
</urlset>
"""
    SITEMAP_PATH.write_text(xml, encoding="utf-8")


def _audio_duration_seconds(local_audio: Path) -> float:
    import subprocess
    for cmd in (
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(local_audio)],
        ["afinfo", str(local_audio)],
    ):
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                if cmd[0] == "ffprobe":
                    return float(res.stdout.strip())
                for line in res.stdout.splitlines():
                    if "estimated duration:" in line:
                        return float(line.split(":")[1].strip().split()[0])
        except Exception:
            pass
    return max(60.0, local_audio.stat().st_size * 8 / 128000.0)


def _fmt_vtt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def build_vtt_transcript(slug: str, md_text: str, duration: float) -> str:
    slug = validate_slug(slug)
    clean_lines = []
    for raw in md_text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"\*(.+?)\*", r"\1", s)
        clean_lines.append(s)
    text = " ".join(clean_lines)
    chunks = [c.strip() for c in re.split(r"(?<=[।.!?])\s+", text) if c.strip()]
    if not chunks:
        chunks = [text] if text else [""]

    total_words = sum(max(1, len(c.split())) for c in chunks)
    vtt_lines = ["WEBVTT", ""]
    t = 0.0
    for c in chunks:
        w = max(1, len(c.split()))
        dt = (w / total_words) * duration
        start = _fmt_vtt_time(t)
        end = _fmt_vtt_time(min(duration, t + dt))
        vtt_lines.append(f"{start} --> {end}")
        vtt_lines.append(c)
        vtt_lines.append("")
        t += dt

    out_path = WRITINGS_DIR / slug / "transcript.vtt"
    if not out_path.resolve().is_relative_to(WRITINGS_DIR.resolve()):
        raise ValueError(f"Transcript path escapes writings directory: {slug!r}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(vtt_lines), encoding="utf-8")
    return f"https://jayahos.com/writings/{slug}/transcript.vtt"


def build_podcast_rss(posts: list) -> int:
    from datetime import datetime, timezone
    from email.utils import format_datetime

    items = []
    for p in posts:
        audio_path = sanitize_url(p.get("audio", ""), allow_root_relative=True)
        if not audio_path:
            continue
        slug = validate_slug(p["slug"])
        title = html.escape(p["title"], quote=True)
        desc = html.escape(p.get("description", ""), quote=True)
        link = f"https://jayahos.com/writings/{slug}/"
        if audio_path.startswith("/"):
            audio_url = f"https://jayahos.com{audio_path}"
            rel_audio = unquote(urlsplit(audio_path).path).lstrip("/")
            local_audio = ROOT / rel_audio
            if not local_audio.resolve().is_relative_to(ROOT.resolve()):
                raise ValueError(f"Audio path escapes repository root: {audio_path!r}")
            length = local_audio.stat().st_size if local_audio.exists() else 0
            duration = _audio_duration_seconds(local_audio) if local_audio.exists() else 180.0
        else:
            audio_url = audio_path
            length = 0
            duration = 180.0
        md_file = POSTS_SRC / f"{slug}.md"
        transcript_url = (
            build_vtt_transcript(slug, md_file.read_text(encoding="utf-8"), duration)
            if md_file.exists()
            else ""
        )
        transcript_tag = (
            f'\n      <podcast:transcript url="{html.escape(transcript_url, quote=True)}" type="text/vtt" language="ne"/>'
            if transcript_url
            else ""
        )
        dt = datetime.strptime(p["date"], "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
        pub_date = format_datetime(dt)
        items.append(
            "    <item>\n"
            f"      <title>{title}</title>\n"
            f"      <link>{html.escape(link, quote=True)}</link>\n"
            f"      <guid isPermaLink=\"true\">{html.escape(link, quote=True)}</guid>\n"
            f"      <pubDate>{html.escape(pub_date, quote=True)}</pubDate>\n"
            f"      <description>{desc}</description>\n"
            f"      <itunes:summary>{desc}</itunes:summary>\n"
            f"      <enclosure url=\"{html.escape(audio_url, quote=True)}\" length=\"{length}\" type=\"audio/mp4\"/>{transcript_tag}\n"
            "    </item>"
        )

    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:podcast="https://podcastindex.org/namespace/1.0">\n'
        '  <channel>\n'
        '    <title>Jayahos</title>\n'
        '    <link>https://jayahos.com/writings/</link>\n'
        '    <atom:link href="https://jayahos.com/podcast.xml" rel="self" type="application/rss+xml"/>\n'
        '    <language>ne</language>\n'
        '    <description>विजय आचार्यका लेख, विचार र संस्मरणहरूको AI-narrated अडियो संस्करण।</description>\n'
        '    <itunes:author>Vijaya Acharya</itunes:author>\n'
        '    <itunes:summary>विजय आचार्यका लेख, विचार र संस्मरणहरूको AI-narrated अडियो संस्करण।</itunes:summary>\n'
        '    <itunes:owner>\n'
        '      <itunes:name>Vijaya Acharya</itunes:name>\n'
        '      <itunes:email>contact@jayahos.com</itunes:email>\n'
        '    </itunes:owner>\n'
        '    <itunes:explicit>false</itunes:explicit>\n'
        '    <itunes:category text="Society &amp; Culture">\n'
        '      <itunes:category text="Personal Journals"/>\n'
        '    </itunes:category>\n'
        '    <itunes:image href="https://jayahos.com/assets/images/podcast-cover.png"/>\n'
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )
    PODCAST_PATH.write_text(rss, encoding="utf-8")
    return len(items)


def main() -> None:
    posts = json.loads(POSTS_JSON.read_text(encoding="utf-8"))
    for post in posts:
        slug = validate_slug(post["slug"])
        md_file = POSTS_SRC / f"{slug}.md"
        if not md_file.exists():
            raise FileNotFoundError(f"Missing Markdown file: {md_file}")
        body_html = md_to_html(md_file.read_text(encoding="utf-8"), post.get("title", ""), post.get("subtitle", ""))
        out_dir = WRITINGS_DIR / slug
        if not out_dir.resolve().is_relative_to(WRITINGS_DIR.resolve()):
            raise ValueError(f"Output directory escapes writings directory: {slug!r}")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_post_html(post, body_html), encoding="utf-8"
        )
        print(f"Built: writings/{slug}/index.html")

    build_sitemap(posts)
    print(f"Updated: sitemap.xml ({len(posts)} articles)")
    ep_count = build_podcast_rss(posts)
    print(f"Updated: podcast.xml ({ep_count} episodes)")


if __name__ == "__main__":
    main()
