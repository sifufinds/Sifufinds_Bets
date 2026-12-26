"""Mostbet festive campaign (26 Dec 2026 to 1 Jan 2027): Telegram, Facebook and X.

Runs are chained: each run of .github/workflows/mostbet_festive.yml waits for
one slot, sends it, then dispatches the next, because GitHub cron has run more
than four hours late here. A wait longer than one job allows is split into hops.
A cron 30 min after each slot resends only the platforms that failed.
LinkedIn is deliberately excluded.

  python agent_mostbet_festive.py --slot d26-0800 [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

STATE = HERE / "mostbet_festive" / ".sent.json"


def utc(year, month, day, hour, minute=0):
    return dt.datetime(year, month, day, hour, minute, tzinfo=dt.timezone.utc)


B = "First kick-off 12:30 GMT / 15:30 EAT"
S = "First kick-off 19:30 GMT / 22:30 EAT"
N = "First kick-off 20:00 GMT / 23:00 EAT"

# slot -> (post number, send time, latest useful time, opening line)
SLOTS = {
    "d25-1800": (1, utc(2026, 12, 25, 18), utc(2026, 12, 25, 23), ""),
    "d26-0800": (1, utc(2026, 12, 26, 8), utc(2026, 12, 26, 11), f"☀️ MATCH DAY. {B}"),
    "d26-1130": (1, utc(2026, 12, 26, 11, 30), utc(2026, 12, 26, 12, 25), f"⏰ ONE HOUR TO GO. {B}"),
    "d26-1230": (1, utc(2026, 12, 26, 12, 30), utc(2026, 12, 26, 14), "🟢 WE ARE UNDER WAY. Six more matches still to come"),
    "d30-0800": (2, utc(2026, 12, 30, 8), utc(2026, 12, 30, 12), f"☀️ MATCH DAY. {S}"),
    "d30-1230": (2, utc(2026, 12, 30, 12, 30), utc(2026, 12, 30, 17), f"🕧 TONIGHT. {S}"),
    "d30-1830": (2, utc(2026, 12, 30, 18, 30), utc(2026, 12, 30, 19, 25), f"⏰ ONE HOUR TO GO. {S}"),
    "j01-0800": (3, utc(2027, 1, 1, 8), utc(2027, 1, 1, 12), f"☀️ MATCH DAY. {N}"),
    "j01-1230": (3, utc(2027, 1, 1, 12, 30), utc(2027, 1, 1, 17), f"🕧 TONIGHT. {N}"),
    "j01-1900": (3, utc(2027, 1, 1, 19), utc(2027, 1, 1, 19, 55), f"⏰ ONE HOUR TO GO. {N}"),
}

CTA = {1: "CLAIM BONUS NOW", 2: "BET NOW", 3: "CLAIM BONUS NOW"}
TAGS = "#Mostbet #PremierLeague #FootballBetting"
X_BODY = {
    1: "🎁 Boxing Day: seven Premier League matches\nVilla v Leeds 12:30\nHull v Liverpool 17:30\nNewcastle v Man City 20:00 (GMT)",
    2: "🔥 Wed 30 Dec: 7 matches, 1 night, 1 slip\nMan Utd v Sunderland 19:30\nFulham v Arsenal 19:30\nVilla v Liverpool 20:15 (GMT)",
    3: "🎆 2027 is Africa's football year\nFri Leeds v Everton 20:00\nSat Liverpool v Coventry 15:00\nSun Man City v Spurs 16:30 (GMT)",
}
_LINK_LINE = re.compile(r"^👉 .*?(https://sifufinds\.com/\S+)$", re.M)


MAX_WAIT = int(5.5 * 3600)
ATTEMPTS = 3
RETRY_WAIT = 5 * 60


def next_slot(slot, now=None):
    """The slot the next chained run should wait for ('' once the campaign ends)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if SLOTS[slot][1] > now:
        return slot
    later = [name for name, (_, when, _, _) in SLOTS.items() if when > now]
    return min(later, key=lambda name: SLOTS[name][1]) if later else ""


def _full_text(number, opening):
    text = (HERE / "mostbet_festive" / f"{number}.txt").read_text(encoding="utf-8").strip()
    return f"{opening}\n\n{text}" if opening else text


def telegram_caption(number, opening):
    text = _full_text(number, opening).replace("&", "&amp;").replace("<", "&lt;")
    return _LINK_LINE.sub(lambda m: f'👉 <a href="{m[1]}">{CTA[number]}</a>', text)


def facebook_message(number, opening):
    text = _LINK_LINE.sub(lambda m: f"👉 {CTA[number]} → {m[1]}", _full_text(number, opening))
    return f"{text}\n\n{TAGS}"


def x_message(number, opening):
    parts = [opening.split(".")[0] if opening else "", X_BODY[number], "Code SIFUKAI",
             f"{CTA[number]} → https://sifufinds.com/mostbet/post{number}",
             "18+ Gamble responsibly. T&Cs apply."]
    return "\n".join(p for p in parts if p)


def image(number):
    return ROOT / "assets" / "social" / "mostbet-festive" / f"{number}.jpg"


def send_telegram(number, opening):
    with image(number).open("rb") as photo:
        r = requests.post(
            f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendPhoto",
            data={"chat_id": os.getenv("TELEGRAM_CHANNEL_USERNAME") or "@sifufinds",
                  "caption": telegram_caption(number, opening), "parse_mode": "HTML"},
            files={"photo": photo}, timeout=60)
    if not r.json().get("ok"):
        print(f"Telegram rejected the post: {r.text[:300]}")
        return False
    return True


def send_facebook(number, opening):
    from agent3_social import post_facebook
    return post_facebook(facebook_message(number, opening), image_path=image(number))


def send_x(number, opening):
    from agent_twitter_posts import _post_playwright_sync
    return _post_playwright_sync(x_message(number, opening), str(image(number)))


SENDERS = {"telegram": send_telegram, "facebook": send_facebook, "x": send_x}


def run(slot, dry_run=False):
    number, when, last, opening = SLOTS[slot]
    if dry_run:
        for name, text in (("telegram", telegram_caption(number, opening)),
                           ("facebook", facebook_message(number, opening)),
                           ("x", x_message(number, opening))):
            print(f"===== {slot} {name} ({len(text)} chars) =====\n{text}\n")
        return 0
    sent = json.loads(STATE.read_text()) if STATE.exists() else {}
    wait = (when - dt.datetime.now(dt.timezone.utc)).total_seconds()
    if wait > MAX_WAIT:
        time.sleep(MAX_WAIT)
        print("Slot is not due yet; the next hop keeps waiting.")
        return 0
    time.sleep(max(0, wait))
    if dt.datetime.now(dt.timezone.utc) >= last:
        print("Slot is over; nothing sent.")
        return 0
    for attempt in range(1, ATTEMPTS + 1):
        for name, sender in SENDERS.items():
            if sent.get(name):
                continue
            try:
                ok = sender(number, opening)
            except Exception as e:  # one platform must never stop the others
                print(f"{name} failed: {type(e).__name__}: {str(e)[:200]}")
                ok = False
            if ok:
                sent[name] = True
                STATE.write_text(json.dumps(sent))
                print(f"Sent to {name}.")
            else:
                print(f"{name}: attempt {attempt} of {ATTEMPTS} failed.")
        if all(sent.get(n) for n in SENDERS) or attempt == ATTEMPTS:
            break
        time.sleep(RETRY_WAIT)
        if dt.datetime.now(dt.timezone.utc) >= last:
            print("Slot is over; no more retries.")
            break
    return 0 if all(sent.get(n) for n in SENDERS) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", required=True, choices=sorted(SLOTS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--next", action="store_true", help="print the next slot to chain")
    args = ap.parse_args()
    if args.next:
        print(next_slot(args.slot))
        sys.exit(0)
    sys.exit(run(args.slot, args.dry_run))
