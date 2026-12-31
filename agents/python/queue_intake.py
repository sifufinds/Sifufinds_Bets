#!/usr/bin/env python3
"""Bring drafts from claude/drafts-* branches into the approval queue.

The scheduled drafting task pushes to its own branch and never to main. Only
files under agents/content_queue/items/ are read, only known fields are kept and
every draft arrives as "pending", so a branch cannot approve or publish itself.

Usage: queue_intake.py [--remote origin]
"""
import argparse
import json
import re
import subprocess

import publish_queue as q

BRANCH_GLOB = "refs/heads/claude/drafts-*"
ITEM_DIR = "agents/content_queue/items/"
ID_RE = re.compile(r"claude-[a-z0-9-]{1,80}")
ALLOWED = ("id", "title", "slug", "excerpt", "body", "tags", "category", "sources",
           "review_notes", "updates", "search_intent")
MAX_BYTES = 100_000
MAX_NEW_PER_RUN = 4


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=q.REPO_ROOT, check=True,
                          capture_output=True, text=True).stdout


def clean(raw: dict) -> dict | None:
    if not isinstance(raw, dict) or not ID_RE.fullmatch(str(raw.get("id", ""))):
        return None
    if not all(isinstance(raw.get(k), str) and raw[k] for k in ("title", "slug", "excerpt", "body")):
        return None
    draft = {k: raw[k] for k in ALLOWED if k in raw}
    return {**draft, "source": "claude", "author": "SifuFinds Editorial Team"}


def branch_drafts(remote: str) -> list[dict]:
    drafts = []
    for line in git("ls-remote", "--heads", remote, BRANCH_GLOB).splitlines():
        ref = line.split("\t", 1)[1]
        git("fetch", "-q", "--depth=1", remote, ref)
        for name in git("ls-tree", "--name-only", "FETCH_HEAD", ITEM_DIR).splitlines():
            if not name.endswith(".json") or int(git("cat-file", "-s", f"FETCH_HEAD:{name}")) > MAX_BYTES:
                continue
            try:
                draft = clean(json.loads(git("show", f"FETCH_HEAD:{name}")))
            except ValueError:
                draft = None
            if draft:
                drafts.append(draft)
            else:
                print(f"  ⚠  ignored malformed draft {name} on {ref}")
    return drafts


def intake(drafts: list[dict]) -> list[str]:
    from agent_sports_blog import load_posts

    posts, added = load_posts(), []
    for draft in drafts:
        if len(added) >= MAX_NEW_PER_RUN or q._path(draft["id"]).exists():
            continue
        item = q.add({**draft, "problems": q.validate(draft, posts + q.queued_as_posts(draft["id"]))})
        added.append(item["id"])
        print(f"  +  {item['id']}: {item['problems'] or 'passes automatic checks'}")
    return added


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--remote", default="origin")
    added = intake(branch_drafts(parser.parse_args().remote))
    print(f"{len(added)} draft(s) queued for review")


if __name__ == "__main__":
    main()
