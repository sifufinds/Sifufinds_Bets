#!/usr/bin/env python3
"""Regenerate sitemap.xml from scratch, crawling all index.html files."""

import os
import json
import re
import hashlib
import subprocess
from datetime import date, datetime

BASE    = os.path.dirname(os.path.abspath(__file__))
DOMAIN  = 'https://sifufinds.com'
TODAY   = date.today().isoformat()

_NOINDEX_RE = re.compile(r'<meta\s+name="robots"\s+content="[^"]*noindex', re.IGNORECASE)


def _is_noindex(index_html_path: str) -> bool:
    """True if the page's own <meta name="robots"> carries noindex.

    Redirect-stub pages (e.g. countries/<slug>/ after the 2026-08-09
    best-betting-in-<slug>/ rename) are intentionally noindex — never submit
    those to Google via sitemap even though the file still physically
    exists (kept only so nested sub-pages retain a non-403 parent dir).
    """
    try:
        with open(index_html_path, encoding='utf-8', errors='ignore') as f:
            head = f.read(4000)
    except OSError:
        return False
    return bool(_NOINDEX_RE.search(head))


LASTMOD_MANIFEST = os.path.join(BASE, 'data', 'sitemap_lastmod.json')
_manifest: dict = {}
_git_dates: dict | None = None
_manifest_dirty = False


def _load_manifest() -> None:
    global _manifest
    try:
        with open(LASTMOD_MANIFEST, encoding='utf-8') as f:
            _manifest = json.load(f)
    except (OSError, json.JSONDecodeError):
        _manifest = {}


def _git_last_commit_dates() -> dict:
    """path -> ISO date of the last commit touching it (one pass over history).

    Only used to seed a page the manifest has never seen, so a first run
    reports when each page really last changed rather than "today".
    """
    global _git_dates
    if _git_dates is not None:
        return _git_dates
    _git_dates = {}
    try:
        shallow = subprocess.run(['git', 'rev-parse', '--is-shallow-repository'], cwd=BASE,
                                 capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        shallow = 'true'
    if shallow != 'false':
        return _git_dates  # shallow history would stamp every page with the graft date
    try:
        out = subprocess.run(
            ['git', 'log', '--format=@@%cs', '--name-only', '--no-renames'],
            cwd=BASE, capture_output=True, text=True, timeout=300, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return _git_dates
    current = None
    for line in out.splitlines():
        if line.startswith('@@'):
            current = line[2:]
        elif line and current:
            _git_dates.setdefault(line, current)  # newest commit comes first
    return _git_dates


# Hash scheme tag. Entries hashed under an older scheme are re-seeded (not
# treated as "changed"), so changing _normalise() never mass-stamps today.
HASH_SCHEME = 'n1:'
_NOISE = [
    re.compile(rb'\?v=\d+'),                  # cache-bust bumps on shared.js/css
    re.compile(rb'20\d\d-\d\d-\d\d(T[\d:.+Z-]*)?'),  # generated ISO dates
    re.compile(rb'(January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d'),
    re.compile(rb'(?i)(c|&copy;|\xc2\xa9)\s*20\d\d'),
]


def _normalise(raw: bytes) -> bytes:
    """Strip bulk-edit noise so only substantive content changes move lastmod."""
    for rx in _NOISE:
        raw = rx.sub(b'', raw)
    return raw


_post_dates: dict | None = None


def _post_published_dates() -> dict:
    """blog/<slug>/index.html -> post's published_at date (seed fallback)."""
    global _post_dates
    if _post_dates is None:
        _post_dates = {}
        try:
            with open(os.path.join(BASE, 'blog', 'posts.json'), encoding='utf-8') as f:
                for post in json.load(f).get('posts', []):
                    if post.get('slug') and post.get('published_at'):
                        _post_dates[f"blog/{post['slug']}/index.html"] = post['published_at'][:10]
        except (OSError, json.JSONDecodeError):
            pass
    return _post_dates


def file_lastmod(url: str) -> str:
    """ISO date this page's content last actually changed.

    The date only moves when the file's content hash differs from the one
    recorded in data/sitemap_lastmod.json. It is never bumped just because a
    build ran or a file was re-checked-out (mtime on a CI checkout is always
    "today", which made all 3,001 URLs claim to be modified every day and
    taught Google to ignore lastmod).
    """
    global _manifest_dirty
    path = url.replace(DOMAIN, '').strip('/')
    for rel in (f'{path}/index.html' if path else 'index.html', path + '.html'):
        fp = os.path.join(BASE, rel)
        if not os.path.isfile(fp):
            continue
        with open(fp, 'rb') as f:
            digest = HASH_SCHEME + hashlib.sha1(_normalise(f.read())).hexdigest()
        entry = _manifest.get(rel)
        if entry and entry.get('hash') == digest:
            return entry['date']
        if entry and str(entry.get('hash', '')).startswith(HASH_SCHEME):
            date_str = TODAY  # content really changed
        else:
            date_str = (_git_last_commit_dates().get(rel)
                        or _post_published_dates().get(rel) or TODAY)
        _manifest[rel] = {'hash': digest, 'date': date_str}
        _manifest_dirty = True
        return date_str
    return TODAY


def _save_manifest() -> None:
    if not _manifest_dirty:
        return
    os.makedirs(os.path.dirname(LASTMOD_MANIFEST), exist_ok=True)
    with open(LASTMOD_MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(dict(sorted(_manifest.items())), f, indent=0, separators=(',', ':'))

# Directories to exclude from crawl
EXCLUDED_DIRS = {
    'agents', 'firecrawl', 'geo-content-writer', 'supabase',
    '.git', '.github', '.venv', '__pycache__', 'node_modules',
    '.claude', 'data',
}

# Priority and changefreq by URL pattern
def classify(url: str):
    path = url.replace(DOMAIN, '').strip('/')

    if path == '':
        return '1.0', 'daily'
    if path in ('tips', 'tips/', 'casino', 'casino/', 'odds', 'odds/', 'blog', 'blog/', 'leagues', 'leagues/'):
        return '0.9', 'hourly'
    if path.startswith('tips/world-cup-2026'):
        return '0.9', 'daily'
    if path.startswith('blog/') and path.count('/') == 1:
        return '0.8', 'weekly'
    if path.startswith('countries/') and path.count('/') == 1:
        return '0.9', 'daily'
    if path.startswith('countries/') and path.count('/') == 2:
        # city page
        return '0.75', 'weekly'
    if path.startswith('best-betting-in-') or path.startswith('best-bonus-in-'):
        # per-country flagship pages — best-betting-in-<slug>/ is each
        # country's geo-routed homepage, best-bonus-in-<slug>/ its sibling
        return '0.9', 'daily'
    if path.startswith('bookmakers/') and path.count('/') == 1:
        # main bookmaker review
        return '0.85', 'weekly'
    if path.startswith('bookmakers/') and path.count('/') == 2:
        # bookmaker × country
        return '0.8', 'weekly'
    if path.startswith('betting/') and path.count('/') == 1:
        # payment method hub
        return '0.8', 'weekly'
    if path.startswith('betting/') and path.count('/') == 2:
        # payment × country or sport × country
        return '0.75', 'weekly'
    if path.startswith('guides/'):
        return '0.7', 'monthly'
    if path.startswith('bonuses/'):
        return '0.75', 'weekly'
    if path.startswith('casino/') or path.startswith('odds/'):
        return '0.7', 'daily'
    if path.startswith('about') or path.startswith('contact'):
        return '0.4', 'monthly'

    return '0.6', 'monthly'


def _tracked_blog_slugs() -> set[str]:
    """Every blog/<slug>/ directory that's actually current per posts.json.

    blog/ accumulates orphaned directories over time (renamed/removed posts,
    a 2026-06-05 merge-conflict incident that required restoring 183 posts)
    whose static HTML is never deleted. collect_urls() used to walk the
    filesystem blindly, so every one of those stale directories kept getting
    resubmitted to Google on every sitemap regen (305 confirmed stale
    directories found in a 2026-07-26 GEO/technical audit). Scoping the blog
    sitemap to posts.json's tracked slugs stops feeding crawlers content the
    site no longer considers current, without touching/deleting any files.
    """
    posts_path = os.path.join(BASE, 'blog', 'posts.json')
    try:
        with open(posts_path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return set()

    locales = ['fr', 'de', 'es', 'pt', 'sw']
    slugs = set()
    for post in data.get('posts', []):
        slug = post.get('slug')
        if not slug:
            continue
        slugs.add(slug)
        slugs.update(f'{slug}-{lg}' for lg in locales)
    return slugs


def collect_urls():
    tracked_blog_slugs = _tracked_blog_slugs()
    urls = []
    for root, dirs, files in os.walk(BASE):
        # Prune excluded directories in-place
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith('.')]

        if 'index.html' not in files:
            continue

        rel = os.path.relpath(root, BASE)
        if rel == '.':
            url = f'{DOMAIN}/'
        else:
            rel_norm = rel.replace(os.sep, '/')
            url = f'{DOMAIN}/{rel_norm}/'

        # Skip analytics, google verification pages
        if any(skip in url for skip in ['/analytics', '/google3', '/gen_', '/.', '/data/']):
            continue

        # Skip pages that carry their own noindex meta (e.g. redirect stubs).
        if _is_noindex(os.path.join(root, 'index.html')):
            continue

        # blog/<slug>/ must still be a real post — see _tracked_blog_slugs().
        if rel.startswith('blog' + os.sep) and rel != 'blog':
            blog_slug = rel[len('blog' + os.sep):].split(os.sep)[0]
            if tracked_blog_slugs and blog_slug not in tracked_blog_slugs:
                continue

        urls.append(url)

    return sorted(set(urls))


CHILD_SITEMAPS = [
    ('sitemap-core.xml',       lambda p: p in ('', 'tips', 'casino', 'odds', 'leagues', 'blog', 'countries',
                                                'bookmakers', 'betting', 'guides', 'bonuses',
                                                'about', 'contact')),
    ('sitemap-countries.xml',  lambda p: p.startswith('countries/') or
                                         p.startswith('best-betting-in-') or
                                         p.startswith('best-bonus-in-')),
    ('sitemap-blog.xml',       lambda p: p.startswith('blog/') and p != 'blog'),
    ('sitemap-tips.xml',       lambda p: p.startswith('tips/')),
    ('sitemap-betting.xml',    lambda p: p.startswith('betting/') or p.startswith('bookmakers/')),
    ('sitemap-guides.xml',     lambda p: p.startswith('guides/') or p.startswith('bonuses/') or
                                         p.startswith('casino/')),
]


def _url_block(url: str) -> list[str]:
    priority, changefreq = classify(url)
    lastmod = file_lastmod(url)
    return [
        '  <url>',
        f'    <loc>{url}</loc>',
        f'    <lastmod>{lastmod}</lastmod>',
        f'    <changefreq>{changefreq}</changefreq>',
        f'    <priority>{priority}</priority>',
        '  </url>',
    ]


def build_child_sitemap(name: str, urls: list[str]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">',
        '',
        f'  <!-- {name} — auto-generated by gen_sitemap.py — {TODAY} — {len(urls)} URLs -->',
        '',
    ]
    for url in sorted(urls):
        lines.extend(_url_block(url))
    lines.append('</urlset>')
    return '\n'.join(lines)


def build_sitemap_index(child_names: list[str], child_lastmods: dict | None = None) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        '',
        f'  <!-- Sitemap index — auto-generated by gen_sitemap.py — {TODAY} -->',
        '',
    ]
    for name in child_names:
        lines += [
            '  <sitemap>',
            f'    <loc>{DOMAIN}/{name}</loc>',
            f'    <lastmod>{(child_lastmods or {}).get(name, TODAY)}T00:00:00+00:00</lastmod>',
            '  </sitemap>',
        ]
    lines.append('</sitemapindex>')
    return '\n'.join(lines)


def main():
    _load_manifest()
    urls = collect_urls()
    print(f'  Found {len(urls)} indexable URLs')

    # Assign each URL to its child sitemap bucket
    buckets: dict[str, list[str]] = {name: [] for name, _ in CHILD_SITEMAPS}
    overflow: list[str] = []
    for url in urls:
        path = url.replace(DOMAIN, '').strip('/')
        assigned = False
        for name, pred in CHILD_SITEMAPS:
            if pred(path):
                buckets[name].append(url)
                assigned = True
                break
        if not assigned:
            overflow.append(url)

    if overflow:
        buckets.setdefault('sitemap-other.xml', []).extend(overflow)

    # Write child sitemaps
    written_names = []
    child_lastmods: dict = {}
    for name, urls_in_bucket in buckets.items():
        if not urls_in_bucket:
            continue
        content = build_child_sitemap(name, urls_in_bucket)
        out_path = os.path.join(BASE, name)
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(content)
        written_names.append(name)
        child_lastmods[name] = max(file_lastmod(u) for u in urls_in_bucket)
        print(f'  ✓  {name} — {len(urls_in_bucket)} URLs')

    # Write sitemap index
    index_content = build_sitemap_index(written_names, child_lastmods)
    index_path = os.path.join(BASE, 'sitemap.xml')
    with open(index_path, 'w', encoding='utf-8') as f:
        f.write(index_content)
    _save_manifest()
    print(f'  ✓  sitemap.xml (index) — {len(written_names)} child sitemaps, {len(urls)} total URLs')


if __name__ == '__main__':
    main()
