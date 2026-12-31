#!/usr/bin/env python3
"""Approval queue for the three planned daily articles.

Slot 1 takes a RapidWombat article, slots 2 and 3 take Claude articles. Nothing
publishes until a person approves it. Items live in agents/content_queue/items/
(never deployed). Breaking and transfer news bots do not use this queue.

  publish_queue.py add FILE.json        queue a draft (status: pending)
  publish_queue.py list
  publish_queue.py approve ID --by NAME
  publish_queue.py reject ID --reason TEXT
  publish_queue.py publish --slot 1|2|3 [--dry-run]

Exit codes: 0 ok or nothing to do, 1 error, 3 slot could not be filled.
Pause by setting "paused": true in agents/content_queue/settings.json.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(Path(__file__).parent), str(REPO_ROOT), str(REPO_ROOT / "scripts")]
QUEUE = REPO_ROOT / "agents" / "content_queue"
POSTS = REPO_ROOT / "blog" / "posts.json"

SLOTS = {1: "rapidwombat", 2: "claude", 3: "claude"}
MIN_WORDS = {"rapidwombat": 300, "claude": 500}
TITLE_LEN = (20, 70)
EXCERPT_LEN = (50, 160)
MAX_TITLE_SIMILARITY = 0.7
MAX_COPIED_SHARE = 0.25
SHINGLE = 6
AFRICA_RE = re.compile(r"\b(africa|african|nigeria|kenya|ghana|south africa|tanzania|uganda|egypt|morocco|"
                       r"ivory coast|senegal|cameroon|zambia|zimbabwe|rwanda|ethiopia|malawi|mozambique|"
                       r"angola|botswana|namibia|afcon|caf|npfl)\b", re.I)
TOPIC_RE = re.compile(r"\b(bet|bets|betting|bookmaker|odds|football|basketball|cricket|tennis|rugby|"
                      r"boxing|sport|sports)\b", re.I)
INTERNAL_LINK_RE = re.compile(r"\]\(https://sifufinds\.com/[^)\s]*\)")
EXTERNAL_LINK_RE = re.compile(r"\]\((https?://(?!sifufinds\.com)[^)\s]+)\)")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _path(item_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", item_id):
        sys.exit(f"invalid id: {item_id!r}")
    return QUEUE / "items" / f"{item_id}.json"


def load(item_id: str) -> dict:
    return json.loads(_path(item_id).read_text(encoding="utf-8"))


def store(item: dict, event: str) -> dict:
    item = {**item, "history": item.get("history", []) + [{"at": now(), "event": event}]}
    path = _path(item["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return item


def items() -> list[dict]:
    found = [json.loads(p.read_text(encoding="utf-8")) for p in (QUEUE / "items").glob("*.json")]
    return sorted(found, key=lambda i: (i.get("created_at", ""), i["id"]))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _shingles(text: str) -> set[tuple]:
    words = _words(text)
    return {tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def validate(item: dict, posts: list[dict]) -> list[str]:
    """Automatic checks only. Factual accuracy is what the human approval is for."""
    from compliance_check import BANNED_PHRASES
    from utils.title_content_match import check_africa_framing

    source, title, body = item.get("source"), item.get("title", ""), item.get("body", "")
    if source not in MIN_WORDS:
        return [f"unknown source {source!r}"]
    others = [p for p in posts if p.get("id") != item["id"]]
    problems = []
    if len(_words(body)) < MIN_WORDS[source]:
        problems.append(f"body under {MIN_WORDS[source]} words")
    if not TITLE_LEN[0] <= len(title) <= TITLE_LEN[1]:
        problems.append(f"title length {len(title)} outside {TITLE_LEN}")
    if not EXCERPT_LEN[0] <= len(item.get("excerpt", "")) <= EXCERPT_LEN[1]:
        problems.append(f"meta description length outside {EXCERPT_LEN}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", item.get("slug", "")):
        problems.append("slug must be lowercase words joined by hyphens")
    elif any(p.get("slug") == item["slug"] for p in others):
        problems.append("slug already used")
    wanted = set(_words(title))
    for post in others:
        have = set(_words(post.get("title", "")))
        if wanted and have and len(wanted & have) / len(wanted | have) >= MAX_TITLE_SIMILARITY:
            problems.append(f"title competes with /blog/{post.get('slug')}/")
            break
    mine = _shingles(body)
    for post in others:
        if mine and len(mine & _shingles(post.get("body", ""))) / len(mine) > MAX_COPIED_SHARE:
            problems.append(f"body duplicates /blog/{post.get('slug')}/")
            break
    if not (AFRICA_RE.search(body) and TOPIC_RE.search(body)):
        problems.append("not about sport or betting for African readers")
    for phrase in BANNED_PHRASES:
        if re.search(phrase, f"{title} {body}", re.I):
            problems.append(f"banned wording: {phrase}")
    mismatch = check_africa_framing(title, item.get("slug", ""), body)
    if mismatch:
        problems.append(f"title/content mismatch: {mismatch}")
    if source == "claude":
        if not INTERNAL_LINK_RE.search(body):
            problems.append("no internal link")
        if not item.get("sources") or not all(s.get("url") and s.get("checked") for s in item["sources"]):
            problems.append("needs sources, each with url and checked date")
    return problems


def dead_links(body: str) -> list[str]:
    """External links that are definitely gone (404/410). Bot blocks are ignored."""
    dead = []
    for url in EXTERNAL_LINK_RE.findall(body):
        try:
            urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "link-check"}), timeout=15)
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                dead.append(url)
        except OSError as exc:
            print(f"  ⚠  could not check {url}: {exc}")
    return dead


def add(draft: dict) -> dict:
    if _path(draft["id"]).exists():
        print(f"  =  already queued: {draft['id']}")
        return load(draft["id"])
    item = {**draft, "status": "pending", "created_at": now(), "history": []}
    return store(item, "queued")


def add_rapidwombat(article: dict) -> dict | None:
    """Queue a raw RapidWombat article. Returns None if already published or queued."""
    from agent_rapidwombat_import import ID_PREFIX, build_post, decode_payload
    from agent_sports_blog import load_posts

    decoded = decode_payload(article)
    item_id = f"{ID_PREFIX}{decoded['id']}"
    posts = load_posts()
    if _path(item_id).exists() or any(p.get("id") == item_id for p in posts):
        return None
    post = build_post(decoded, None, {p.get("slug") for p in posts})
    draft = {**post, "source": "rapidwombat", "cover_image": decoded["cover_image"]}
    return add({**draft, "problems": validate(draft, posts)})


def set_status(item_id: str, status: str, note: str) -> None:
    item = load(item_id)
    if item["status"] == "published":
        sys.exit(f"{item_id} is already published")
    if status == "approved":
        from agent_sports_blog import load_posts
        problems = validate(item, load_posts())
        if problems:
            store({**item, "problems": problems}, "approval refused")
            sys.exit("cannot approve:\n  - " + "\n  - ".join(problems))
    store({**item, "status": status, "problems": []}, f"{status}: {note}")
    print(f"  ✓  {item_id} {status}")


def to_post(item: dict) -> dict:
    keys = ("id", "category", "title", "slug", "excerpt", "body", "author", "image_color",
            "image_icon", "tags", "featured", "bookmaker_featured", "read_time")
    defaults = {"category": "betting", "author": "Sifu Kai", "image_color": "#f2c464", "image_icon": "📊",
                "tags": [], "featured": False, "bookmaker_featured": "",
                "read_time": max(3, round(len(item["body"].split()) / 200))}
    return {**{k: item.get(k, defaults.get(k)) for k in keys},
            "published_at": now(), "_source": item["source"]}


def publish(slot: int, dry_run: bool) -> int:
    if json.loads((QUEUE / "settings.json").read_text()).get("paused"):
        print("publishing is paused")
        return 0
    from agent_sports_blog import load_posts, save_posts

    today = now()[:10]
    queue = items()
    if any(i.get("slot") == slot and i.get("published_at", "").startswith(today) for i in queue):
        print(f"slot {slot} already published today")
        return 0
    source = SLOTS[slot]
    posts = load_posts()
    for item in (i for i in queue if i["status"] == "approved" and i["source"] == source):
        done = {"status": "published", "slot": slot, "published_at": now()}
        if any(p.get("id") == item["id"] for p in posts):
            store({**item, **done}, "already in posts.json")
            continue
        problems = validate(item, posts) + [f"dead link {u}" for u in dead_links(item["body"])]
        if problems:
            print(f"  ✗  {item['id']}: {'; '.join(problems)}")
            if not dry_run:
                store({**item, "status": "failed", "problems": problems}, "failed validation")
            continue
        post = to_post(item)
        if dry_run:
            print(f"  would publish {item['id']} → /blog/{post['slug']}/")
            return 0
        from agent_rapidwombat_import import save_cover_image
        from generate_blog_feature_image import ensure_feature_image

        cover = save_cover_image(item["cover_image"], post["slug"]) if item.get("cover_image") else None
        post["feature_image"] = cover or ensure_feature_image(post)
        save_posts([post] + posts)
        store({**item, **done}, f"published to /blog/{post['slug']}/")
        print(f"  ✓  published /blog/{post['slug']}/")
        return 0
    print(f"  ✗  slot {slot}: no approved {source} article is ready")
    return 3


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("add").add_argument("file", type=Path)
    sub.add_parser("list")
    approve = sub.add_parser("approve")
    approve.add_argument("id")
    approve.add_argument("--by", required=True)
    reject = sub.add_parser("reject")
    reject.add_argument("id")
    reject.add_argument("--reason", required=True)
    pub = sub.add_parser("publish")
    pub.add_argument("--slot", type=int, choices=sorted(SLOTS), required=True)
    pub.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.cmd == "add":
        from agent_sports_blog import load_posts
        draft = json.loads(args.file.read_text(encoding="utf-8"))
        item = add({**draft, "problems": validate(draft, load_posts())})
        print(f"  +  {item['id']}: {item['problems'] or 'passes automatic checks'}")
    elif args.cmd == "list":
        for i in items():
            print(f"{i['status']:<10}{i['source']:<13}{i['id']}  {i['title']}")
    elif args.cmd == "approve":
        set_status(args.id, "approved", f"by {args.by} (facts and rights checked)")
    elif args.cmd == "reject":
        set_status(args.id, "rejected", args.reason)
    else:
        sys.exit(publish(args.slot, args.dry_run))


if __name__ == "__main__":
    main()
