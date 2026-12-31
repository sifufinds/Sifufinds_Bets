#!/usr/bin/env python3
"""Recommend an action for every blog post. Changes nothing.

Writes docs/content-inventory.csv. Recommendations are rule-based triage for a
human to confirm, not decisions. docs/gsc_pages.csv (url,clicks,impressions)
protects pages that already get Search Console traffic.
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOP = set("the a an and of in for to on with at is how what 2026 2027".split())
SIMILAR = 0.7
THIN_WORDS = 600


def tokens(title: str) -> frozenset:
    return frozenset(re.findall(r"[a-z0-9]+", title.lower())) - STOP


def similar_to_newer(posts: list) -> dict:
    """slug -> slug of a newer post with a near-identical title."""
    seen, index, out = [], {}, {}
    for post in sorted(posts, key=lambda p: p.get("published_at", ""), reverse=True):
        mine = tokens(post.get("title", ""))
        candidates = Counter(i for t in mine for i in index.get(t, ()))
        for i, shared in candidates.most_common():
            other, slug = seen[i]
            if shared / len(mine | other) >= SIMILAR:
                out[post["slug"]] = slug
                break
        for t in mine:
            index.setdefault(t, []).append(len(seen))
        seen.append((mine, post["slug"]))
    return out


def recommend(post: dict, words: int, twin: str, traffic: tuple) -> tuple[str, str]:
    title = post.get("title", "").lower()
    recent = post.get("published_at", "") >= "2026-12-01"
    if traffic[0] or traffic[1] >= 10:
        return "keep and improve", "already gets search traffic"
    if "world cup" in title:
        return "update or noindex", "World Cup 2026 has ended"
    if twin:
        return "merge or redirect", f"near-identical title to /blog/{twin}/"
    if re.search(r"bonus|promo|free bet|offer", title):
        return "update", "check the offer terms are still current"
    if post.get("category") in ("transfers", "sportnews") and not recent:
        return "noindex candidate", "dated news with no recorded search traffic"
    if words < THIN_WORDS:
        return "improve or noindex", f"{words} words (length alone is not proof)"
    return "keep", "no rule matched"


def main() -> None:
    posts = json.loads((ROOT / "blog" / "posts.json").read_text(encoding="utf-8"))["posts"]
    with open(ROOT / "docs" / "gsc_pages.csv", newline="") as f:
        gsc = {r["url"]: (int(r["clicks"]), int(r["impressions"])) for r in csv.DictReader(f)}
    twins = similar_to_newer(posts)
    totals = Counter()
    with open(ROOT / "docs" / "content-inventory.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["url", "published", "category", "words", "clicks", "impressions", "action", "reason"])
        for post in posts:
            url = f"/blog/{post['slug']}/"
            words = len(post.get("body", "").split())
            traffic = gsc.get(url, (0, 0))
            action, reason = recommend(post, words, twins.get(post["slug"], ""), traffic)
            totals[action] += 1
            out.writerow([url, post.get("published_at", "")[:10], post.get("category", ""), words,
                          *traffic, action, reason])
    print(len(posts), dict(totals))


if __name__ == "__main__":
    main()
