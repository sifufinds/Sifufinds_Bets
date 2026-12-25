#!/usr/bin/env python3
"""
SifuFinds — Real-time countries page data updater.

Scrapes live bonus offers and bookmaker availability free-only (trafilatura
-> Jina Reader, via agents/python/utils/free_scrape.py with
allow_firecrawl=False — Firecrawl is scoped exclusively to the
tips/odds/leagues pipelines, not this one) plus Apify REST API, then writes
data/countries_live.json for the frontend to consume.

Run:     python3 update_countries.py
Schedule: every 4–6 hours via cron or GitHub Actions
"""

import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "agents" / "python"))
from utils.free_scrape import scrape as _free_scrape  # noqa: E402

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
SCRAPER_STATE = BASE_DIR / "agents" / "python" / "scraper_state.json"
LIVE_OUT = DATA_DIR / "countries_live.json"
CANDIDATES = BASE_DIR / "agents" / "python" / "offer_candidates.json"

NOW = datetime.now(timezone.utc).isoformat()

# ── Bookmaker promo pages to scrape ───────────────────────────────────────────
BOOKMAKER_PAGES = [
    # Nigeria — use promotions / registration pages where bonus text appears
    ("Bet9ja",            "https://www.bet9ja.com/register"),
    ("1xBet Nigeria",     "https://1xbet.com/en/promo"),
    ("Betway Nigeria",    "https://www.betway.com/en-ng/promotions/sports/"),
    ("Sportybet Nigeria", "https://www.sportybet.com/ng/promotion/"),
    ("Melbet Nigeria",    "https://melbet.com/en/promo/"),
    ("BetWinner Nigeria", "https://betwinner.com/en/promo/"),
    # Kenya
    ("SportPesa Kenya",   "https://www.sportpesa.co.ke/promotions"),
    ("Betway Kenya",      "https://www.betway.com/en-ke/promotions/sports/"),
    ("Odibets Kenya",     "https://odibets.com/promotions"),
    # South Africa
    ("Hollywoodbets",     "https://www.hollywoodbets.net/promotions/"),
    ("Supabets",          "https://www.supabets.com/promotions"),
    ("TicTacBets",        "https://www.tictacbets.co.za/promotions"),
    ("Betway South Africa", "https://www.betway.com/en-za/promotions/sports/"),
    # Pan-Africa
    ("Paripesa",          "https://paripesa.bet/en/promo/"),
    ("HelaBet",           "https://www.helabet.com/promotions"),
]

# ── Apify Google Search queries (one per priority country) ────────────────────
APIFY_QUERIES = [
    ("NG", "best betting sites Nigeria 2026 bonus"),
    ("KE", "best betting sites Kenya 2026 bonus"),
    ("ZA", "best betting sites South Africa 2026 bonus"),
    ("GH", "best betting sites Ghana 2026 bonus"),
    ("TZ", "best betting sites Tanzania 2026 bonus"),
    ("UG", "best betting sites Uganda 2026 bonus"),
    ("ZM", "best betting sites Zambia 2026"),
    ("RW", "best betting sites Rwanda 2026"),
    ("CM", "best betting sites Cameroon 2026"),
    ("SN", "best betting sites Senegal 2026"),
]

# ── Regex patterns for extracting bonus amounts ───────────────────────────────
BONUS_PATTERNS = [
    # Currency-first patterns: ₦1,200,000 / R25 / KSh 50,000 / GH₵500
    r"(?:up to|get|earn|claim|win|receive)\s*[^\n]{0,30}?(₦[\d,]+(?:\.\d+)?(?:,\d+)*)",
    r"(?:up to|get|earn|claim|win|receive)\s*[^\n]{0,30}?(R[\d,]+(?:\.\d+)?(?:,\d+)*)",
    r"(?:up to|get|earn|claim|win|receive)\s*[^\n]{0,30}?(KSh\s*[\d,]+)",
    r"(?:up to|get|earn|claim|win|receive)\s*[^\n]{0,30}?(GH₵[\d,]+)",
    r"(?:up to|get|earn|claim|win|receive)\s*[^\n]{0,30}?(TSh\s*[\d,]+)",
    # Percentage patterns
    r"(\d{2,3}%\s*(?:first\s*deposit|welcome|match|bonus))",
    # Freebet patterns
    r"([\w₦R$£€]+\s*[\d,]+\s*free\s*bet)",
    r"(free\s*bet\s*of\s*[\w₦R$£€]+\s*[\d,]+)",
]


def fc_scrape(url: str, out_name: str) -> str | None:
    """Free-first scrape (trafilatura -> Jina Reader) via agents/python/utils/
    free_scrape.py, Firecrawl-free (allow_firecrawl=False). Previously called
    the Firecrawl CLI exclusively for all 16 bookmaker pages every run
    (~5x/day, no free fallback at all) — a direct violation of the repo's
    "Multi-Source Scraping, Firecrawl-Last" standing rule, and (together with
    update_predictions.py's identical Firecrawl-only pattern, fixed
    separately) the primary cause of running out of Firecrawl credits in the
    first week of usage (see AGENT-KNOWLEDGE.md 2026-07-28). Migrated off
    Firecrawl entirely (not just last-resort) on 2026-08-09: this feeds
    countries_live.json, which powers the homepage/country pages/etc., not
    tips/odds/leagues — Firecrawl usage is now scoped exclusively to those
    three pipelines. Bonus/promo pages are marketing content, not long-form
    articles, so trafilatura's readability extraction often returns nothing
    for them (confirmed live testing) — Jina Reader is what actually carries
    this most of the time. `extract_bonus()` below is plain regex over
    whatever text comes back, so it works identically regardless of which
    free layer supplied it.
    """
    return _free_scrape(url, name=out_name, min_chars=200, allow_firecrawl=False) or None


# The amount must sit near welcome wording, on a line that is not about something else
_WELCOME = re.compile(r"welcome|new (?:registered )?(?:customer|player|user)|first deposit|sign[- ]?up|regist|joining", re.I)
_NOT_WELCOME = re.compile(r"refer|jackpot|stands? a chance|raffle|prize|draw|loyalty", re.I)


def extract_bonus(content: str) -> str | None:
    """Extract a welcome-offer string from scraped page content."""
    if not content:
        return None
    for pattern in BONUS_PATTERNS:
        for m in re.finditer(pattern, content, re.IGNORECASE):
            start = content.rfind("\n", 0, m.start()) + 1
            end = content.find("\n", m.end())
            line = content[start:end if end != -1 else len(content)]
            if _NOT_WELCOME.search(line) or not _WELCOME.search(content[max(0, m.start() - 200):m.end() + 200]):
                continue
            # Normalise whitespace and cap length
            return re.sub(r"\s+", " ", m.group(1).strip())[:80]
    return None


def apify_google_search(query: str, token: str, max_results: int = 5) -> list[dict]:
    """Run Apify google-search-scraper and return results. Returns [] on error."""
    api_url = "https://api.apify.com/v2/acts/apify~google-search-scraper/run-sync-get-dataset-items"
    payload = json.dumps({
        "queries": query,
        "maxPagesPerQuery": 1,
        "resultsPerPage": max_results,
    }).encode()
    req = urllib.request.Request(
        f"{api_url}?token={token}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return []


def apify_rag_browser(query: str, token: str) -> str:
    """Run apify/rag-web-browser for a query and return text. Returns '' on error."""
    api_url = "https://api.apify.com/v2/acts/apify~rag-web-browser/run-sync-get-dataset-items"
    payload = json.dumps({"query": query, "maxResults": 3}).encode()
    req = urllib.request.Request(
        f"{api_url}?token={token}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            items = json.loads(resp.read().decode())
            return " ".join(
                i.get("text", "") or i.get("markdown", "") for i in items
            )
    except Exception:
        return ""


def load_live() -> dict:
    """Load existing countries_live.json or scaffold empty structure."""
    if LIVE_OUT.exists():
        try:
            return json.loads(LIVE_OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"updated": NOW, "v": 2, "bookmakers": {}, "countries": {}}


def save_live(data: dict) -> None:
    data["updated"] = NOW
    DATA_DIR.mkdir(exist_ok=True)
    LIVE_OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"  💾  Saved → {LIVE_OUT}")


def merge_scraper_state(live: dict) -> None:
    """Pull current_offer from agents/python/scraper_state.json."""
    if not SCRAPER_STATE.exists():
        return
    try:
        state = json.loads(SCRAPER_STATE.read_text(encoding="utf-8"))
        for name, info in state.items():
            if "current_offer" in info and info["current_offer"]:
                bk = live["bookmakers"].setdefault(name, {})
                bk["top"] = info["current_offer"]
                bk["last_verified"] = info.get("last_success", NOW)
        print(f"  ✓  Merged {len(state)} entries from scraper_state.json")
    except Exception as e:
        print(f"  ✗  scraper_state merge error: {e}")


# ── Static bookmaker counts from shared.js (source of truth until Apify updates) ─
STATIC_COUNTS = {
    "NG": 34, "KE": 51, "GH": 26, "ZA": 58, "TZ": 22, "UG": 21,
    "ZM": 13, "ET": 1,  "CI": 4,  "CM": 8,  "SN": 6,  "RW": 8,
    "ZW": 14, "MW": 10, "MZ": 16, "AO": 9,  "CD": 2,  "BW": 11,
    "NA": 15, "EG": 5,  "MA": 4,  "SL": 3,  "LR": 8,
}


def main() -> None:
    """Collect offer candidates for human review. Publishes nothing.

    The patterns above take the first amount that looks like a bonus, which is
    not reliable enough to put on the site. Approve one with:
        python3 scripts/offers.py approve "<bookmaker name>"
    """
    print(f"\n🔄  SifuFinds offer candidate collector\n    {NOW}\n")
    queue = json.loads(CANDIDATES.read_text(encoding="utf-8")) if CANDIDATES.exists() else {}
    scraped = 0
    for name, url in BOOKMAKER_PAGES:
        slug = re.sub(r"[^\w]", "-", name.lower())
        print(f"    Scraping {name} …", end=" ", flush=True)
        content = fc_scrape(url, slug)
        if not content:
            print("✗  scrape failed")
            continue
        scraped += 1
        bonus = extract_bonus(content)
        known = queue.get(name, {})
        if bonus and bonus != known.get("offer"):
            queue[name] = {"offer": bonus, "source": url, "first_seen": NOW,
                           "status": "Verification pending"}
            print(f"✓  new candidate: {bonus[:50]}")
        else:
            print("✓  nothing new")
        time.sleep(1)  # be polite
    if not scraped:
        sys.exit("Every scrape failed - treating this run as broken.")
    CANDIDATES.write_text(json.dumps(queue, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
