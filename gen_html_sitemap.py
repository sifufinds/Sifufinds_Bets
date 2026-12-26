#!/usr/bin/env python3
"""HTML sitemap: plain <a> links to every indexable page, so crawlers can
reach all of them within three clicks of the homepage.

Without it (2026-12-26) 924 of 2,298 indexable pages could not be reached by
static links: blog lists, tips and bookmaker grids are rendered by JavaScript.

Run after any generator:  python3 gen_html_sitemap.py
"""
import html
import os
import re
import shutil

from gen_sitemap import DOMAIN, collect_urls

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = 'site-map'
PER_PAGE = 200
SECTIONS = (
    ('countries', 'Country Guides', ('countries/', 'best-betting-in-', 'best-bonus-in-')),
    ('bookmakers', 'Bookmaker Reviews', ('bookmakers/',)),
    ('betting', 'Payments and Sports', ('betting/', 'casino/', 'bonuses/', 'guides/')),
    ('tips', 'Betting Tips', ('tips/', 'odds/')),
    ('blog', 'Blog Posts', ('blog/',)),
    ('more', 'More Pages', ('',)),
)


def section_of(path: str) -> str:
    return next(key for key, _, prefixes in SECTIONS if path.startswith(prefixes))


def page_label(path: str) -> str:
    """The page's own <title> without the site suffix, else its slug."""
    try:
        with open(os.path.join(BASE, path, 'index.html'), encoding='utf-8', errors='ignore') as f:
            match = re.search(r'<title>(.*?)</title>', f.read(8000), re.S)
    except OSError:
        match = None
    title = re.sub(r'\s*\|\s*SifuFinds.*$', '', html.unescape(match.group(1))) if match else ''
    return title.strip() or path.strip('/').split('/')[-1].replace('-', ' ').title()


def render(slug: str, title: str, description: str, items: list[tuple[str, str]]) -> str:
    canonical = f'{DOMAIN}/{slug}/'
    links = '\n'.join(f'<li><a href="{html.escape(h)}">{html.escape(t)}</a></li>' for h, t in items)
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{canonical}">
<meta property="og:url" content="{canonical}">
<meta property="og:title" content="{html.escape(title)}">
<style>body{{font-family:Georgia,serif;max-width:60rem;margin:0 auto;padding:1.5rem;line-height:1.6;color:#14211a;background:#fbfaf6}}a{{color:#0b6b3a}}ul{{columns:20rem;column-gap:2rem;padding-left:1.1rem}}li{{break-inside:avoid;margin-bottom:.4rem}}</style>
</head>
<body>
<p><a href="/">SifuFinds home</a> · <a href="/{OUT}/">Site map</a></p>
<h1>{html.escape(title.split(' | ')[0])}</h1>
<ul>
{links}
</ul>
<p>18+ only. Please gamble responsibly. <a href="/responsible/">Responsible gambling</a> · <a href="https://www.begambleaware.org" rel="noopener noreferrer">BeGambleAware</a></p>
</body>
</html>
'''


def write(slug: str, content: str) -> None:
    folder = os.path.join(BASE, slug)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(content)


def main() -> None:
    paths = [u[len(DOMAIN):].lstrip('/') for u in collect_urls()]
    paths = [p for p in paths if p and not p.startswith(OUT + '/')]
    grouped: dict[str, list[str]] = {key: [] for key, _, _ in SECTIONS}
    for path in paths:
        grouped[section_of(path)].append(path)

    shutil.rmtree(os.path.join(BASE, OUT), ignore_errors=True)
    hub = []
    for key, name, _ in SECTIONS:
        pages = grouped[key]
        total = (len(pages) + PER_PAGE - 1) // PER_PAGE
        for n in range(total):
            chunk = pages[n * PER_PAGE:(n + 1) * PER_PAGE]
            slug = f'{OUT}/{key}-{n + 1}'
            label = f'{name}, page {n + 1} of {total}'
            write(slug, render(slug, f'{label} | SifuFinds',
                               f'Browse {name.lower()} on SifuFinds, page {n + 1} of {total}. '
                               'Find the page you need and compare before you bet.',
                               [(f'/{p}', page_label(p)) for p in chunk]))
            hub.append((f'/{slug}/', label))
    write(OUT, render(OUT, 'Site Map: Every SifuFinds Page | SifuFinds',
                      'Every SifuFinds page in one place: country guides, bookmaker reviews, '
                      'payment guides, tips and blog posts. Browse and compare.', hub))
    print(f'site map: {len(paths)} pages linked across {len(hub)} list pages')


if __name__ == '__main__':
    main()
