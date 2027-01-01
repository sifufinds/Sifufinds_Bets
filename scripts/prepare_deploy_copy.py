#!/usr/bin/env python3
"""Fix-ups applied to the CI deploy copy (nothing is committed back).

1. English blog posts list every translation that exists. Pages are generated
   once, so posts translated later never linked back and Google ignored the pair.
2. The homepage heading carries the current month even before JavaScript runs.
3. The blog index gets post summaries only. Article bodies made it a 27 MB
   blocking script; each article has its own page.
4. shared.js and shared.css are versioned by content, so a change reaches
   returning visitors without editing thousands of pages.

Usage: prepare_deploy_copy.py --root DIR
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

SITE = "https://sifufinds.com"
LOCALES = ("fr", "de", "es", "pt", "sw")
HREFLANG_RE = re.compile(r'[ \t]*<link rel="alternate" hreflang="[^"]+" href="[^"]*">\n?')
NOINDEX_RE = re.compile(r'<meta name="robots" content="[^"]*noindex')
HERO_MONTH_RE = re.compile(r'(<span id="hero-mon">)[^<]*(</span>)')


def _indexable(page: Path) -> bool:
    return page.is_file() and not NOINDEX_RE.search(page.read_text(encoding="utf-8", errors="replace"))


def hreflang_block(slug: str, locales: list[str]) -> str:
    links = [("en", slug)] + [(lg, f"{slug}-{lg}") for lg in locales] + [("x-default", slug)]
    return "".join(f'<link rel="alternate" hreflang="{lg}" href="{SITE}/blog/{s}/">\n' for lg, s in links)


def sync_hreflang(root: Path) -> int:
    blog = root / "blog"
    groups: dict[str, list[str]] = {}
    for locale in LOCALES:
        for page in blog.glob(f"*-{locale}/index.html"):
            slug = page.parent.name[: -len(locale) - 1]
            if _indexable(blog / slug / "index.html") and _indexable(page):
                groups.setdefault(slug, []).append(locale)
    changed = 0
    for slug, locales in groups.items():
        block = hreflang_block(slug, locales)
        for name in [slug] + [f"{slug}-{lg}" for lg in locales]:
            page = blog / name / "index.html"
            old = page.read_text(encoding="utf-8")
            matches = list(HREFLANG_RE.finditer(old))
            if not matches:
                continue
            new = old[: matches[0].start()] + block + HREFLANG_RE.sub("", old[matches[0].start():])
            if new != old:
                page.write_text(new, encoding="utf-8")
                changed += 1
    return changed


def stamp_month(root: Path, now: datetime) -> bool:
    home = root / "index.html"
    old = home.read_text(encoding="utf-8")
    new = HERO_MONTH_RE.sub(rf"\g<1>{now:%B %Y}\g<2>", old)
    home.write_text(new, encoding="utf-8")
    return new != old


CARD_FIELDS = ("id", "slug", "title", "excerpt", "category", "tags", "author", "published_at",
               "read_time", "image_color", "image_icon", "feature_image", "stars",
               "bookmaker_featured")
ASSET_RE = re.compile(r"(shared\.(?:js|css))\?v=[\w-]+")


def slim_blog_index(root: Path) -> int:
    data = json.loads((root / "blog" / "posts.json").read_text(encoding="utf-8"))
    cards = [{k: post[k] for k in CARD_FIELDS if k in post} for post in data["posts"]]
    payload = json.dumps({**data, "posts": cards}, ensure_ascii=False, separators=(",", ":"))
    (root / "blog" / "posts-data.js").write_text(f"window.POSTS_DATA={payload};\n", encoding="utf-8")
    return len(cards)


def version_assets(root: Path) -> int:
    versions = {name: hashlib.sha1((root / "assets" / name).read_bytes()).hexdigest()[:8]
                for name in ("shared.js", "shared.css")}
    changed = 0
    for page in root.rglob("*.html"):
        old = page.read_text(encoding="utf-8", errors="surrogateescape")
        new = ASSET_RE.sub(lambda m: f"{m[1]}?v={versions[m[1]]}", old)
        if new != old:
            page.write_text(new, encoding="utf-8", errors="surrogateescape")
            changed += 1
    return changed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root
    print(f"hreflang: rewrote {sync_hreflang(root)} pages")
    print(f"homepage month updated: {stamp_month(root, datetime.now(timezone.utc))}")
    print(f"blog index: {slim_blog_index(root)} post summaries")
    print(f"asset versions: rewrote {version_assets(root)} pages")


if __name__ == "__main__":
    main()
