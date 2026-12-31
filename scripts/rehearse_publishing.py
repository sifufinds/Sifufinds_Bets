#!/usr/bin/env python3
"""Rehearse all three publishing slots against the real site, without publishing.

Adds one test article per slot to a throwaway queue, publishes them into the
checked-out posts.json, builds the pages and runs every deploy gate. Nothing is
committed. It edits the working copy, so it only runs in CI.

Usage: rehearse_publishing.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "agents" / "python"), str(ROOT), str(ROOT / "scripts")]

import publish_queue as q  # noqa: E402
from run_publish_slot import BUILD, Runner  # noqa: E402

TOPICS = {
    1: ("rapidwombat", "rehearsal-mobile-money-records", "Keeping mobile money records as a Ghana bettor",
        "mobile money statement, deposit receipt and monthly football budget"),
    2: ("claude", "rehearsal-kickoff-time-zones", "Reading kick-off times across East African time zones",
        "kick-off clock, fixture list and football match reminder"),
    3: ("claude", "rehearsal-void-match-settlement", "What happens to a Nigerian bet on an abandoned match",
        "abandoned match, settlement rule and returned football stake"),
}


def draft(slot: int) -> dict:
    source, slug, title, subject = TOPICS[slot]
    sentences = " ".join(
        f"Point {n} of the {slug} rehearsal concerns the {subject}, checked by reader number {n * slot * 7}."
        for n in range(1, 61))
    body = (f"This rehearsal article is about football betting in Ghana, Kenya and Nigeria.\n\n"
            f"## Detail\n\n{sentences}\n\n[Guides](https://sifufinds.com/guides/)\n\n"
            "Only bet if you are 18 or over, and set a limit first.\n")
    return {"id": f"{source}-{slug}", "source": source, "title": title, "slug": slug, "body": body,
            "excerpt": "A rehearsal article used to test the publishing queue. It is never committed or deployed.",
            "category": "betting", "tags": ["Ghana", "Kenya", "Nigeria"],
            "sources": [{"url": "https://sifufinds.com/", "checked": "2027-01-01"}]}


def check(label: str, ok: bool) -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {label}", flush=True)
    if not ok:
        sys.exit(1)


def main() -> None:
    if not os.getenv("CI"):
        sys.exit("refusing to run outside CI: this edits blog/posts.json")
    from agent_sports_blog import load_posts

    q.QUEUE = Path(tempfile.mkdtemp())
    (q.QUEUE / "settings.json").write_text('{"paused": false}')
    before = len(load_posts())

    check("missing article is reported for an empty slot", q.publish(1, False) == q.EXIT_UNFILLED)
    for slot in TOPICS:
        item = q.add(draft(slot))
        check(f"slot {slot} test article passes validation: {q.validate(item, load_posts())}",
              not q.validate(item, load_posts()))
        q.set_status(item["id"], "approved", "rehearsal")
    for slot, (source, slug, *_rest) in TOPICS.items():
        check(f"slot {slot} publishes", q.publish(slot, False) == 0)
        item = q.load(f"{source}-{slug}")
        check(f"slot {slot} took its {source} article", item["status"] == "published" and item["slot"] == slot)
        check(f"slot {slot} cannot publish twice today", q.publish(slot, False) == 0)
    check("exactly three posts were added", len(load_posts()) == before + 3)
    check("site pages build and every deploy gate passes", Runner(ROOT, BUILD).gates_pass())
    for _source, slug, *_rest in TOPICS.values():
        check(f"page exists for {slug}", (ROOT / "blog" / slug / "index.html").is_file())


if __name__ == "__main__":
    main()
