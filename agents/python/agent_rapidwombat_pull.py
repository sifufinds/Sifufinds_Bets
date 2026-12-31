"""
RapidWombat Pull Agent
Fetches new articles from the RapidWombat project API into the approval queue
(publish_queue.py). Nothing is published here: a person approves each article
and slot 1 of publish_queue.yml publishes at most one a day.

Usage: python3 agent_rapidwombat_pull.py [--dry-run]
Needs RAPIDWOMBAT_API_KEY. Never commit it.
"""
import argparse
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
load_dotenv(Path(__file__).parent / ".env")

from agent_rapidwombat_import import ID_PREFIX, ArticleRejected  # noqa: E402

BASE_URL = "https://api.rapidwombat.com/api/integrations/project/articles/"
PAGE_SIZE = 100
TIMEOUT_SECS = 30


def _headers() -> dict:
    key = os.environ.get("RAPIDWOMBAT_API_KEY", "").strip()
    if not key:
        sys.exit("RAPIDWOMBAT_API_KEY is not set in agents/python/.env")
    return {"X-PROJECT-API-KEY": key, "Content-Type": "application/json"}


def list_article_ids(headers: dict) -> list[dict]:
    items, offset = [], 0
    while True:
        resp = requests.get(BASE_URL, headers=headers, timeout=TIMEOUT_SECS,
                            params={"limit": PAGE_SIZE, "offset": offset})
        resp.raise_for_status()
        page = resp.json().get("results", [])
        items.extend(page)
        if len(page) < PAGE_SIZE:
            return items
        offset += PAGE_SIZE


def fetch_article(headers: dict, article_id: str) -> dict:
    resp = requests.get(f"{BASE_URL}{article_id}/", headers=headers, timeout=TIMEOUT_SECS)
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from agent_sports_blog import load_posts
    from publish_queue import QUEUE, add_rapidwombat

    have = {p.get("id") for p in load_posts()} | {p.stem for p in (QUEUE / "items").glob("*.json")}
    headers = _headers()

    queued = skipped = rejected = 0
    for item in list_article_ids(headers):
        if f"{ID_PREFIX}{item['id']}" in have:
            skipped += 1
            continue
        article = fetch_article(headers, item["id"])
        if not (article.get("title") or "").strip() or not (article.get("content") or "").strip():
            skipped += 1  # unfinished draft on the RapidWombat side
            continue
        try:
            if args.dry_run:
                print(f"  would queue: {article['title']}")
                queued += 1
            elif add_rapidwombat(article):
                queued += 1
        except ArticleRejected as exc:
            rejected += 1
            print(f"  ✗  {article['id']} rejected: {exc}")

    print(f"Done: {queued} {'would be ' if args.dry_run else ''}queued for approval, {skipped} skipped, {rejected} rejected")


if __name__ == "__main__":
    main()
