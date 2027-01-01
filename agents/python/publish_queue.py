#!/usr/bin/env python3
"""Approval queue for the three planned daily articles.

Slot 1 takes a RapidWombat article, slots 2 and 3 take Claude articles. Nothing
publishes until a person approves it. Items live in agents/content_queue/items/
(never deployed). Breaking and transfer news bots do not use this queue.

  publish_queue.py add FILE.json        queue a draft (status: pending)
  publish_queue.py list
  publish_queue.py approve ID --by NAME
  publish_queue.py reject ID --reason TEXT
  publish_queue.py fail ID --reason TEXT
  publish_queue.py publish --slot 1|2|3 [--dry-run]

An item with "updates": "<slug>" replaces that existing post in place (same
URL, same publish date) instead of creating a competing page.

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
EXIT_UNFILLED = 3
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


FIRST_HAND_RE = re.compile(
    r"SifuFinds[^.]{0,80}\b(tests?|tested|testing|tracks?|tracking|verif(?:y|ies|ied)|validat\w+)\b", re.I)
UNCHECKED_RE = re.compile(
    r"\b(unverified|not opened|not accessed|network blocked|search excerpt only|"
    r"could not verify|unable to verify|verification failed|source unavailable|"
    r"not independently checked)\b", re.I)


def eligible(item: dict, settings: dict) -> bool:
    """Apply non-negotiable source and rights gates before approval state."""
    source = item.get("source")
    status = item.get("status")
    if source not in SLOTS.values():
        return False
    if source == "rapidwombat" and not settings.get("rapidwombat_republication_rights_confirmed", False):
        return False
    if status == "approved":
        return True
    if not settings.get("auto_approve", False):
        return False
    if status == "failed":
        failures = item.get("problems", [])
        return bool(failures) and all(
            p.startswith(("source could not be accessed", "source unavailable:")) for p in failures
        )
    if status != "pending":
        return False
    if source == "claude":
        sources = item.get("sources", [])
        if not sources or not all(
            isinstance(src, dict) and src.get("url", "").startswith("https://") and src.get("checked")
            for src in sources
        ):
            return False
    return not UNCHECKED_RE.search(item.get("review_notes", ""))


def _public_https_url(url: str) -> bool:
    """Reject non-HTTPS, credential-bearing, local and private-literal source URLs."""
    from ipaddress import ip_address
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return False
        host = parsed.hostname.rstrip(".").lower()
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
            return False
        try:
            address = ip_address(host)
        except ValueError:
            return True
        return address.is_global
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not follow source redirects: the destination has not been vetted."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def source_access_problems(item: dict) -> list[str]:
    problems = []
    for source in item.get("sources", []):
        url = source.get("url", "") if isinstance(source, dict) else ""
        if not _public_https_url(url):
            problems.append(f"invalid or non-public HTTPS source URL: {url!r}")
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 SifuFindsSourceCheck/1.0"})
            opener = urllib.request.build_opener(_NoRedirect)
            with opener.open(req, timeout=15) as response:
                if not 200 <= response.status < 300 or not response.read(1024 * 1024):
                    problems.append(f"source unavailable: {url}")
        except urllib.error.HTTPError as exc:
            if exc.code in (408, 425, 429, 500, 502, 503, 504):
                problems.append(f"source could not be accessed ({type(exc).__name__}): {url}")
            else:
                problems.append(f"source unavailable: {url}")
        except Exception as exc:
            problems.append(f"source could not be accessed ({type(exc).__name__}): {url}")
    return problems

def validate(item: dict, posts: list[dict]) -> list[str]:
    """Automatic checks only. Factual accuracy is what the human approval is for."""
    from compliance_check import BANNED_PHRASES
    from utils.title_content_match import check_africa_framing

    source, title, body = item.get("source"), item.get("title", ""), item.get("body", "")
    if source not in MIN_WORDS:
        return [f"unknown source {source!r}"]
    target = item.get("updates")
    others = [p for p in posts if p.get("id") != item["id"] and not (target and p.get("slug") == target)]
    problems = []
    if target:
        if item.get("slug") != target:
            problems.append("an update must keep the existing slug")
        if not any(p.get("slug") == target for p in posts):
            problems.append(f"nothing to update at /blog/{target}/")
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
    if source == "rapidwombat" and FIRST_HAND_RE.search(body):
        problems.append("claims SifuFinds tested or verified something; no such testing is recorded")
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


def queued_as_posts(skip_id: str = "") -> list[dict]:
    """Articles still waiting, so a new draft cannot duplicate one of them."""
    return [i for i in items() if i["status"] in ("pending", "approved") and i["id"] != skip_id]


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
    return add({**draft, "problems": validate(draft, posts + queued_as_posts(item_id))})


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


def apply_to_posts(item: dict, post: dict, posts: list[dict]) -> list[dict]:
    """New list of posts with this article added, or merged over the one it updates."""
    if not item.get("updates"):
        return [post] + posts
    changes = {k: post[k] for k in ("title", "excerpt", "body", "tags", "read_time")}
    changes.update(updated_at=now(), _queue_id=item["id"])
    return [{**p, **changes} if p.get("slug") == item["updates"] else p for p in posts]


def already_published(item: dict, posts: list[dict]) -> bool:
    return any(p.get("id") == item["id"] or p.get("_queue_id") == item["id"] for p in posts)


def to_post(item: dict) -> dict:
    keys = ("id", "category", "title", "slug", "excerpt", "body", "author", "image_color",
            "image_icon", "tags", "featured", "bookmaker_featured", "read_time")
    defaults = {"category": "betting", "author": "Sifu Kai", "image_color": "#f2c464", "image_icon": "📊",
                "tags": [], "featured": False, "bookmaker_featured": "",
                "read_time": max(3, round(len(item["body"].split()) / 200))}
    return {**{k: item.get(k, defaults.get(k)) for k in keys},
            "published_at": now(), "_source": item["source"]}


def publish_item(item: dict, posts: list[dict], save_posts) -> None:
    from agent_rapidwombat_import import save_cover_image
    from generate_blog_feature_image import ensure_feature_image

    post = to_post(item)
    if item.get("updates"):
        # The generator only builds missing pages, so drop the old one.
        (REPO_ROOT / "blog" / item["updates"] / "index.html").unlink(missing_ok=True)
    else:
        cover = save_cover_image(item["cover_image"], post["slug"]) if item.get("cover_image") else None
        post["feature_image"] = cover or ensure_feature_image(post)
    save_posts(apply_to_posts(item, post, posts))


def publish(slot: int, dry_run: bool) -> int:
    settings = json.loads((QUEUE / "settings.json").read_text())
    if settings.get("paused"):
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
    # A person's approvals go first, then auto-approved drafts.
    ready = sorted((i for i in queue if i["source"] == source and eligible(i, settings)),
                   key=lambda i: i["status"] != "approved")
    for item in ready:
        if already_published(item, posts):
            # Recorded without a slot, so it cannot use up today's publication.
            if not dry_run:
                store({**item, "status": "published", "published_at": ""}, "already on the site")
            continue
        try:
            problems = validate(item, posts)
            if item.get('source') == 'claude':
                problems += source_access_problems(item)
            problems += [f"dead link {u}" for u in dead_links(item["body"])]
            if not problems:
                if dry_run:
                    print(f"  would publish {item['id']} → /blog/{item['slug']}/")
                    return 0
                publish_item(item, posts, save_posts)
        except Exception as exc:  # one broken article must not block the others
            problems = [f"{type(exc).__name__}: {exc}"]
        if problems:
            print(f"  ✗  {item['id']}: {'; '.join(problems)}")
            if not dry_run:
                store({**item, "status": "failed", "problems": problems}, "failed validation")
            continue
        store({**item, "status": "published", "slot": slot, "published_at": now()},
              f"published to /blog/{item['slug']}/")
        print(f"  ✓  published /blog/{item['slug']}/")
        return 0
    print(f"  ✗  slot {slot}: no approved {source} article is ready")
    return EXIT_UNFILLED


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
    failed = sub.add_parser("fail")
    failed.add_argument("id")
    failed.add_argument("--reason", required=True)
    pub = sub.add_parser("publish")
    pub.add_argument("--slot", type=int, choices=sorted(SLOTS), required=True)
    pub.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.cmd == "add":
        from agent_sports_blog import load_posts
        draft = json.loads(args.file.read_text(encoding="utf-8"))
        item = add({**draft, "problems": validate(draft, load_posts() + queued_as_posts(draft["id"]))})
        print(f"  +  {item['id']}: {item['problems'] or 'passes automatic checks'}")
    elif args.cmd == "list":
        for i in items():
            print(f"{i['status']:<10}{i['source']:<13}{i['id']}  {i['title']}")
    elif args.cmd == "approve":
        set_status(args.id, "approved", f"by {args.by} (facts and rights checked)")
    elif args.cmd == "reject":
        set_status(args.id, "rejected", args.reason)
    elif args.cmd == "fail":
        set_status(args.id, "failed", args.reason)
    else:
        sys.exit(publish(args.slot, args.dry_run))


if __name__ == "__main__":
    main()
