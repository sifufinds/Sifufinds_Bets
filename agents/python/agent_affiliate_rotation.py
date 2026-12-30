"""
Affiliate Rotation Agent — SifuFinds

Every visible brand with a real affiliate link gets, per UTC day:
  - 3 offer posts (a different country / angle each time)
  - 1 "did you know" post
on Telegram, Facebook and Instagram. Owner request 2026-12-29.
X gets only X_DAILY_LIMIT of those posts, and only through the official API.

Offers come from assets/shared.js (the figures the site itself shows), so a post
never quotes something the site does not. Hidden brands are excluded by
load_bookmakers(). No licence claims are made in any post.

Usage:
  python agent_affiliate_rotation.py --dry-run           # print today's plan
  python agent_affiliate_rotation.py --once              # post what is due, one slot
  python agent_affiliate_rotation.py --run-minutes 300   # keep posting on schedule
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from utils.affiliate_links import masked_url, has_promo_code, PROMO_CODE
from utils.site_data import load_bookmakers, load_country_data

STATE_FILE = Path(__file__).parent / "affiliate_rotation_state.json"
SITE_URL = "https://sifufinds.com"

# Matched in order against each BOOKS url. None = same platform as another brand
# already listed (Mebet is a second tracking ID for Melbet), so not posted twice.
TRACKING_LINKS: list[tuple[str, str | None]] = [
    ("d_5833716m", None),
    ("refpa3665.com", "Melbet"),
    ("reffpa.com", "1xBet"),
    ("fluxbrox.com", "22Bet"),
    ("bwredir.com", "BetWinner"),
    ("combodef.com", "Paripesa"),
    ("lb-aff.com", "Linebet"),
    ("omxbjm.com", "MostBet"),
    ("1212fghnna.com", "HelaBet"),
    ("fairpaff.top", "FairPari"),
    ("goaffnk.com", "Rasbet"),
    ("refpa49781.com", "WinWinBet"),
    ("megapari-229404.com", "MegaPari"),
    ("refpazitag.top", "MegaPari"),
    ("dbbt.me", "DB Bet"),
    ("wyn.one/ypVtmzViWB", "AfricaSports"),
    ("wyn.one/tSRJVdkVbS", "LekkerBets"),
    ("wyn.one/bKrTslNnVH", "BetNeptune"),
    ("wyn.one/yhmPSkfpAY", "AceLucky"),
]

OFFERS_PER_DAY = 3
X_DAILY_LIMIT = 5        # owner 2026-12-30: stay well inside X's rules
WINDOW_START_HOUR = 4    # UTC (07:00 EAT, 05:00 WAT)
WINDOW_HOURS = 18
MIN_GAP_SECONDS = 4 * 60
RETRY_AFTER_SECONDS = 10 * 60
MAX_TRIES = 3
BREAKER_FAILS = 3
BREAKER_HOURS = 6
PLATFORMS = ("telegram", "facebook", "instagram", "x")

FOOTER = "18+ | Bet responsibly | BeGambleAware.org | T&Cs apply | #ad"


# ── BRAND DATA ────────────────────────────────────────────────────────────────

def load_brands() -> dict[str, list[dict]]:
    """{brand: [site entry per country]} for every visible affiliate brand."""
    countries = load_country_data()
    brands: dict[str, list[dict]] = {}
    for code, books in load_bookmakers().items():
        country = countries.get(code, {})
        for book in books:
            url = book.get("url", "")
            match = next((name for part, name in TRACKING_LINKS if part in url), None)
            if match and country.get("name"):
                brands.setdefault(match, []).append(
                    {**book, "country": country["name"], "flag": country.get("flag", "🌍")}
                )
    return brands


def promo_code(brand: str, entry: dict) -> str | None:
    """SIFUKAI / SIFU only. Third-party codes in the data are never pushed."""
    text = f"{entry.get('off', '')} {entry.get('terms', '')}"
    found = re.search(r"\b(SIFUKAI|SIFU)\b", text)
    if found:
        return found.group(1)
    return PROMO_CODE if has_promo_code(brand) else None


def min_deposit(entry: dict) -> str | None:
    value = str(entry.get("min", "")).strip()
    return None if value.lower() in ("", "varies") else value


def clean_offer(entry: dict) -> str:
    """Offer headline without an embedded promo code (it gets its own line)."""
    return re.sub(r"\s*[,–-]?\s*[Uu]se (promo )?[Cc]ode \w+", "", entry.get("off", "")).strip()


def key_terms(entry: dict) -> str:
    """First sentences of the site's terms, minus code/boilerplate."""
    parts = re.split(r"(?<=\.)\s+", entry.get("terms", ""))
    keep = [p for p in parts
            if not re.search(r"code|T&Cs|18\+|official site|^Confirm", p, re.I)]
    return " ".join(keep[:3])


# ── FACTS ─────────────────────────────────────────────────────────────────────

GENERIC_TIPS = [
    "Before you claim any {brand} bonus, check the minimum odds. A qualifying bet below that line usually does not count towards wagering.",
    "A {brand} free bet often returns the winnings but not the stake. Read that line before you pick your odds.",
    "Bonuses at {brand}, like most bookmakers, can expire. Note the expiry date on the day you claim.",
    "Set a deposit limit before your first bet at {brand}. It is the easiest way to keep a bonus from costing more than it gives.",
    "Verify your {brand} account early. Doing ID checks before you win avoids a delayed first withdrawal.",
    "Use the same name on your {brand} account and your payment method. A mismatch is a common reason withdrawals get held.",
    "Accumulator wagering at {brand} or anywhere else is harder than it looks: every leg must win. Never raise your stake just to clear a bonus.",
]


def facts_for(brand: str, entries: list[dict]) -> list[str]:
    facts: list[str] = []
    if len(entries) > 1:
        facts.append(f"SifuFinds lists {brand} offers for {len(entries)} African countries, "
                     f"and the bonus and minimum deposit change from one to the next.")
    for e in entries:
        where = e["country"]
        if min_deposit(e):
            facts.append(f"In {where}, the listed minimum deposit at {brand} is {min_deposit(e)}.")
        if e.get("pms"):
            facts.append(f"{brand} payment options listed for {where}: {', '.join(e['pms'][:5])}.")
        wager = re.search(r"Wager x(\d+)", e.get("terms", ""))
        amount = re.fullmatch(r"(\D+?)\s?([\d,]+)", str(e.get("top", "")).strip())
        if wager and amount:
            total = int(amount.group(2).replace(",", "")) * int(wager.group(1))
            symbol = amount.group(1)
            gap = " " if symbol[-1].isalpha() else ""
            facts.append(f"{brand}'s {where} bonus has x{wager.group(1)} wagering. If that applies to a full "
                         f"{e['top']} bonus, you would need {symbol}{gap}{total:,} in qualifying bets "
                         f"before withdrawing it.")
    facts.extend(t.format(brand=brand) for t in GENERIC_TIPS)
    return facts


# ── PLAN ──────────────────────────────────────────────────────────────────────

def build_plan(day: date, brands: dict[str, list[dict]] | None = None) -> list[dict]:
    """Every post for one UTC day, in posting order, evenly spaced. All brands
    get one post before any brand gets its next one."""
    brands = brands or load_brands()
    names = sorted(brands)
    ordinal = day.toordinal()
    plan = []
    for round_no in range(OFFERS_PER_DAY + 1):
        for offset in range(len(names)):
            name = names[(offset + ordinal) % len(names)]
            entries = brands[name]
            if round_no < OFFERS_PER_DAY:
                entry = entries[(ordinal * OFFERS_PER_DAY + round_no) % len(entries)]
                plan.append({"brand": name, "kind": "offer", "angle": round_no, "entry": entry})
            else:
                facts = facts_for(name, entries)
                pick = ordinal + names.index(name)  # so two brands do not share a tip today
                plan.append({"brand": name, "kind": "fact", "fact": facts[pick % len(facts)],
                             "entry": entries[ordinal % len(entries)]})
    start = datetime(day.year, day.month, day.day, WINDOW_START_HOUR, tzinfo=timezone.utc)
    step = timedelta(hours=WINDOW_HOURS) / max(len(plan), 1)
    for i, slot in enumerate(plan):
        slot["id"] = i
        slot["due"] = start + step * i
    for k in range(min(X_DAILY_LIMIT, len(plan))):  # spread across the day
        plan[k * len(plan) // X_DAILY_LIMIT]["x"] = True
    return plan


# ── MESSAGES ──────────────────────────────────────────────────────────────────

HEADLINES = ["🔥 {brand} offer in {country}", "🎁 New to {brand}? {country} welcome offer",
             "📋 {brand} {country}: the offer and the small print"]


def body_lines(slot: dict) -> list[str]:
    brand, entry = slot["brand"], slot["entry"]
    if slot["kind"] == "fact":
        return [f"💡 Did you know? {brand}", "", slot["fact"]]
    lines = [f"{HEADLINES[slot['angle']].format(brand=brand, country=entry['country'])} {entry['flag']}",
             "", clean_offer(entry)]
    if slot["angle"] == 2 and key_terms(entry):
        lines.append(key_terms(entry))
    if min_deposit(entry):
        lines.append(f"Minimum deposit: {min_deposit(entry)}")
    code = promo_code(brand, entry)
    if code:
        lines.append(f"Promo code: {code}")
    return lines


def message(slot: dict, platform: str) -> str:
    link = masked_url(slot["brand"])
    cta = "CLAIM OFFER" if slot["kind"] == "offer" else "VISIT " + slot["brand"].upper()
    tag = "#" + re.sub(r"\W", "", slot["brand"])
    if platform == "telegram":
        body = "\n".join(html.escape(line, quote=False) for line in body_lines(slot))
        return f'{body}\n\n👉 <a href="{link}">{cta}</a>\n\n<i>{FOOTER.replace("&", "&amp;")}</i>'
    if platform == "x":
        return tweet(slot, link, tag)
    return "\n".join(body_lines(slot)) + f"\n\n{cta} → {link}\n\n{tag} #SifuFinds #SportsBetting\n\n{FOOTER}"


def tweet(slot: dict, link: str, tag: str) -> str:
    """Fits 280 characters as X counts them (any URL = 23, emoji = 2)."""
    from utils.tweet_text import tweet_len, TWEET_MAX
    tail = f"\n\n{link}\n\n{tag} 18+ T&Cs #ad"
    lines = [line for line in body_lines(slot) if line]
    while len(lines) > 1 and tweet_len("\n".join(lines) + tail) > TWEET_MAX:
        lines.pop()
    text = "\n".join(lines)
    while tweet_len(text + tail) > TWEET_MAX:
        text = text.rsplit(" ", 1)[0]
    return text + tail


# ── SENDING ───────────────────────────────────────────────────────────────────

def instagram_account_id() -> str:
    """Configured ID, else whatever Instagram account is linked to the Page."""
    known = os.getenv("INSTAGRAM_BUSINESS_ACCOUNT_ID", "")
    page, token = os.getenv("FACEBOOK_PAGE_ID", ""), os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN", "")
    if known or not (page and token):
        return known
    import requests
    try:
        reply = requests.get(f"https://graph.facebook.com/v19.0/{page}",
                             params={"fields": "instagram_business_account", "access_token": token},
                             timeout=15).json()
        return reply.get("instagram_business_account", {}).get("id", "")
    except (requests.RequestException, ValueError) as e:
        print(f"⚠ Instagram lookup failed: {type(e).__name__}")
        return ""


def build_senders() -> dict:
    """Only platforms with credentials. A missing one is reported, not faked."""
    senders: dict = {}
    if os.getenv("TELEGRAM_SESSION_STRING") or os.getenv("TELEGRAM_BOT_TOKEN"):
        from agent_telegram_offers import send_to_channel
        senders["telegram"] = lambda slot: send_to_channel(message(slot, "telegram"))
    if os.getenv("FACEBOOK_PAGE_ID") and os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN"):
        senders["facebook"] = send_facebook
    ig_id = instagram_account_id()
    if ig_id:
        import agent3_social
        agent3_social.INSTAGRAM_ACCOUNT_ID = ig_id
        senders["instagram"] = lambda slot: agent3_social.post_instagram(message(slot, "instagram"))
    from agent_twitter_posts import _post_tweet, _API_KEYS
    if all(os.getenv(k, "").strip() for k in _API_KEYS):  # never the browser login
        senders["x"] = lambda slot: _post_tweet(message(slot, "x"))
    for platform in PLATFORMS:
        if platform not in senders:
            print(f"⚠ {platform}: not configured, skipping")
    # AFFILIATE_PLATFORMS (repo variable) limits which platforms are switched on.
    enabled = os.getenv("AFFILIATE_PLATFORMS", ",".join(PLATFORMS)).lower().split(",")
    enabled = {p.strip() for p in enabled}
    print(f"Posting to: {', '.join(p for p in senders if p in enabled) or 'nothing'}")
    return {p: send for p, send in senders.items() if p in enabled}


def send_facebook(slot: dict) -> bool:
    from agent3_social import post_facebook
    from utils.social_image import build_social_image, brand_color
    entry = slot["entry"]
    fact = slot["kind"] == "fact"
    image = build_social_image(
        headline=slot["brand"] if fact else f"{slot['brand']}: {clean_offer(entry)}",
        tag="Did You Know" if fact else f"{entry['country']} Offer",
        color_hex=brand_color(slot["brand"]),
        subtext="18+ | Bet responsibly",
        out_name="affiliate_card.png",
    )
    return post_facebook(message(slot, "facebook"), image_path=image)


# ── STATE + SCHEDULE ──────────────────────────────────────────────────────────

def load_state(now: datetime, plan: list[dict]) -> dict:
    today = now.date().isoformat()
    try:
        state = json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        # First ever run: do not flood the channels with the morning's backlog.
        past = [s for s in plan if s["due"] < now - timedelta(minutes=20)]
        state = {"date": today, "slots": {str(s["id"]): {"skipped": True} for s in past}}
    if state.get("date") != today:
        state = {"date": today, "slots": {}, "breakers": state.get("breakers", {})}
    state.setdefault("breakers", {})
    return state


def breaker_open(state: dict, platform: str, now: datetime) -> bool:
    until = state["breakers"].get(platform, {}).get("until")
    return bool(until) and datetime.fromisoformat(until) > now


def next_due(plan: list[dict], state: dict, now: datetime) -> dict | None:
    for slot in plan:
        if slot["due"] > now:
            return None
        record = state["slots"].get(str(slot["id"]), {})
        if record.get("skipped") or record.get("done") or record.get("tries", 0) >= MAX_TRIES:
            continue
        last = record.get("last")
        if last and (now - datetime.fromisoformat(last)).total_seconds() < RETRY_AFTER_SECONDS:
            continue
        return slot
    return None


def post_slot(slot: dict, state: dict, senders: dict, now: datetime) -> None:
    record = state["slots"].setdefault(str(slot["id"]), {"ok": [], "tries": 0})
    record["tries"] += 1
    record["last"] = now.isoformat()
    pending = []
    for platform, send in senders.items():
        if platform == "x" and not slot.get("x"):
            continue
        if platform in record["ok"] or breaker_open(state, platform, now):
            continue
        try:
            sent = send(slot)
        except Exception as e:  # one platform must never stop the others
            print(f"✗ {platform}: {type(e).__name__}: {e}")
            sent = False
        breaker = state["breakers"].setdefault(platform, {"fails": 0})
        if sent:
            record["ok"].append(platform)
            breaker["fails"] = 0
        else:
            breaker["fails"] += 1
            pending.append(platform)
            if breaker["fails"] >= BREAKER_FAILS:
                breaker["until"] = (now + timedelta(hours=BREAKER_HOURS)).isoformat()
                print(f"⏸ {platform}: {breaker['fails']} failures in a row, pausing {BREAKER_HOURS}h")
    record["done"] = not [p for p in pending if not breaker_open(state, p, now)]
    print(f"{'✓' if record['ok'] else '✗'} {slot['brand']} {slot['kind']} → "
          f"{', '.join(record['ok']) or 'nothing'}", flush=True)


def commit_state() -> None:
    """Persist after every post so a killed job never double posts (CI only)."""
    if not os.getenv("GITHUB_ACTIONS"):
        return
    def git(*args: str) -> int:
        return subprocess.run(["git", *args], cwd=STATE_FILE.parent).returncode
    git("add", STATE_FILE.name)
    if git("diff", "--cached", "--quiet") == 0:
        return
    git("commit", "-q", "-m", f"affiliate-rotation: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")
    for _ in range(5):
        if git("push", "-q") == 0:
            return
        git("fetch", "-q", "origin", "main")
        if git("rebase", "--autostash", "-X", "theirs", "FETCH_HEAD") != 0:
            git("rebase", "--abort")
        time.sleep(5)
    print("✗ Could not push state after 5 attempts")
    sys.exit(1)


def run(run_minutes: int) -> int:
    senders = build_senders()
    if not senders:
        print("✗ No platform is configured")
        return 1
    deadline = time.monotonic() + run_minutes * 60
    plan, plan_day, brands = [], None, load_brands()
    posted = delivered = 0
    while True:
        now = datetime.now(timezone.utc)
        if now.date() != plan_day:
            plan_day, plan = now.date(), build_plan(now.date(), brands)
        state = load_state(now, plan)
        slot = next_due(plan, state, now)
        if slot:
            post_slot(slot, state, senders, now)
            STATE_FILE.write_text(json.dumps(state, indent=1))
            commit_state()
            posted += 1
            delivered += bool(state["slots"][str(slot["id"])]["ok"])
        else:
            STATE_FILE.write_text(json.dumps(state, indent=1))
        if time.monotonic() >= deadline:
            break
        time.sleep(MIN_GAP_SECONDS if slot else 60)
    print(f"Posted {delivered}/{posted} due slots")
    return 1 if posted and not delivered else 0


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
    parser = argparse.ArgumentParser(description="SifuFinds affiliate rotation poster")
    parser.add_argument("--dry-run", action="store_true", help="Print today's plan, send nothing")
    parser.add_argument("--once", action="store_true", help="Post at most one due slot")
    parser.add_argument("--run-minutes", type=int, default=0, help="Keep posting for this long")
    args = parser.parse_args()
    if args.dry_run:
        for s in build_plan(datetime.now(timezone.utc).date()):
            print(f"──── {s['due']:%H:%M} UTC\n{message(s, 'facebook')}")
        sys.exit(0)
    sys.exit(run(0 if args.once else args.run_minutes))
