"""
Adds the topics rivals cover to guides we already publish.

The new text is written only from SifuFinds' own country and bookmaker data.
It is rejected (and nothing is changed) if it contains a number that isn't in
that data, a link, an overstated gambling claim or an em dash.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

HISTORY_PATH = Path(__file__).parent.parent / "competitor_intel" / "refreshed.json"
MIN_WORDS, MAX_WORDS = 150, 600
REFRESH_COOLDOWN_DAYS = 60

# Topics that can be answered from our own data. Others (tax rates, test
# results, payout times) would need facts we don't hold, so they stay in the
# report for a person to research.
SAFE_TOPICS = {
    "Payment methods", "Licensing and regulation", "Registration steps",
    "Responsible gambling", "Welcome bonus terms", "Mobile apps",
    "Sports and markets covered",
}
BANNED = re.compile(
    r"guaranteed|risk[- ]free|sure (win|bet)|can'?t lose|we (tested|tried|timed)|"
    r"https?://|\]\(|<|—|–|"
    r"\blicensed\b|punters|this guide|landscape|leverage|seamless|robust|vibrant|"
    r"crucial|unlock|elevate|navigate|informed decision|delve|furthermore|moreover",
    re.I,
)

SYSTEM_PROMPT = """You are a UK sports-betting journalist adding sections to an existing guide.
Write ONLY the new sections, in markdown, each starting with a "## " heading.
Use UK English. 200 to 450 words in total. Use ONLY the facts in the data given:
never add a number, date, fee, limit, tax rate, payout time or claim of testing
that is not there. No links, no em dashes, no HTML, no FAQ section, no intro or
sign-off. Never say bookmakers are licensed, safe or regulated; tell readers
to check the regulator's register. If the data cannot support a topic, leave that topic out."""


def _numbers(text: str) -> set[str]:
    text = re.sub(r"^\s*\d{1,2}[.)]\s", "", text, flags=re.M)  # list numbering is not a fact
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text)}


def validate_addition(addition: str, facts: str) -> list[str]:
    problems = []
    words = len(addition.split())
    if not MIN_WORDS <= words <= MAX_WORDS:
        problems.append(f"length {words} words")
    if not addition.lstrip().startswith("## "):
        problems.append("does not start with an H2")
    if re.search(r"^#\s", addition, re.M) or re.search(r"faq|frequently asked", addition, re.I):
        problems.append("contains an H1 or FAQ")
    match = BANNED.search(addition)
    if match:
        problems.append(f"banned content: {match.group(0)!r}")
    year = str(datetime.now(timezone.utc).year)
    invented = _numbers(addition) - _numbers(facts) - {year, "18"}
    if invented:
        problems.append(f"numbers not in our data: {sorted(invented)}")
    return problems


def insert_before_faq(body: str, addition: str) -> str:
    match = re.search(r"^##\s+(FAQs?|Frequently Asked)", body, re.M | re.I)
    at = match.start() if match else len(body)
    head, tail = body[:at].rstrip(), body[at:]
    return f"{head}\n\n{addition.strip()}\n\n{tail}".rstrip() + "\n"


def find_guide(finding: dict, posts: list[dict]) -> dict | None:
    """The published guide that targets this keyword's country and angle."""
    keyword = finding["keyword"].lower()
    country = finding["country"].lower()
    for phrase in ("best betting sites", "best betting bonus", "safest betting apps"):
        if phrase in keyword:
            for post in posts:
                haystack = f"{post.get('title', '')} {post.get('slug', '')}".lower().replace("-", " ")
                # The phrase must appear as a phrase, or match previews qualify.
                if country in haystack and phrase in haystack:
                    return post
    return None


def _load_history() -> dict:
    try:
        return json.loads(HISTORY_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _recently_refreshed(history: dict, slug: str) -> bool:
    stamp = history.get(slug, {}).get("at")
    if not stamp:
        return False
    return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).days < REFRESH_COOLDOWN_DAYS


def refresh_guides(findings: list[dict], limit: int) -> list[str]:
    """Refresh up to `limit` guides for keywords we don't rank for. Returns slugs."""
    from agent_priority_writer import _bookmaker_block, _country_block, _COUNTRY_CODE_BY_NAME
    from agent_sports_blog import load_posts, save_posts
    from llm import AIProvidersExhausted, ask_long

    posts = load_posts()
    history = _load_history()
    done: list[str] = []
    for finding in findings:
        if len(done) >= limit:
            break
        topics = [t for t in finding["gaps"] if t in SAFE_TOPICS]
        post = find_guide(finding, posts)
        code = _COUNTRY_CODE_BY_NAME.get(finding["country"])
        if finding["our_position"] or not topics or not post or not code:
            continue
        slug = post["slug"]
        if slug in done or _recently_refreshed(history, slug):
            continue
        facts = f"{_country_block(code)[0]}\n\n{_bookmaker_block(code)}"
        prompt = (f"Guide title: {post['title']}\nTopics to add: {', '.join(topics)}\n\n"
                  f"DATA:\n{facts}\n\nSections already in the guide (do not repeat):\n"
                  + "\n".join(re.findall(r"^##.*$", post.get("body", ""), re.M)))
        try:
            addition = ask_long(SYSTEM_PROMPT, prompt, prefer_accuracy=True).strip()
        except AIProvidersExhausted:
            print("  ✗ All LLM providers exhausted, no more refreshes this run")
            break
        problems = validate_addition(addition, facts)
        if problems:
            print(f"  ✗ {slug}: rejected ({'; '.join(problems)})")
            continue
        updated = {**post, "body": insert_before_faq(post.get("body", ""), addition)}
        posts = [updated if p is post else p for p in posts]
        history = {**history, slug: {"at": datetime.now(timezone.utc).isoformat(), "topics": topics}}
        done.append(slug)
        print(f"  ✓ refreshed {slug}: {', '.join(topics)}")

    if done:
        save_posts(posts)
        HISTORY_PATH.parent.mkdir(exist_ok=True)
        HISTORY_PATH.write_text(json.dumps(history, indent=2))
    return done
