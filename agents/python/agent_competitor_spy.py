"""
Competitor Spy Agent — weekly. Finds who ranks for SifuFinds' money keywords,
reads their ranking pages with Firecrawl, compares them with ours, then:

  1. writes a report to competitor_intel/report-YYYY-MM-DD.md
  2. feeds every keyword we don't rank for, with the competitors' topic list,
     into keyword_opportunities.json (read by agent_content_priority.py and
     agent_priority_writer.py)
  3. refreshes up to --refresh existing guides with the missing topics
     (utils/competitor_refresh.py)

Only competitors' STRUCTURE (headings, length, tables, FAQs) is used. Their
text is never copied.

Firecrawl spend is hard-capped at MAX_CREDITS per run.

Usage:
    python agent_competitor_spy.py [--dry-run] [--refresh 2] [--countries 8]
"""
import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
load_dotenv(HERE / ".env")

from utils.affiliate_links import BRAND_SLUGS
from utils.countries import AFRICAN_COUNTRIES
from utils.logger import log

INTEL_DIR = HERE / "competitor_intel"
OPPS_PATH = HERE / "keyword_opportunities.json"

MAX_CREDITS = 500
SEARCH_COST, SCRAPE_COST = 2, 1
PAGES_PER_KEYWORD = 3
TOP_N = 10
OUR_DOMAIN = "sifufinds.com"
API = "https://api.firecrawl.dev/v2"

QUERY_TEMPLATES = (
    ("best betting sites {country} {year}", "best-betting-in-{slug}"),
    ("best betting bonus {country} {year}", "best-bonus-in-{slug}"),
    ("safest betting apps {country} {year}", "best-betting-in-{slug}"),
)
# Not content competitors: social, reference and app-store results.
IGNORED_DOMAINS = (
    "facebook.com", "youtube.com", "reddit.com", "tiktok.com", "x.com",
    "twitter.com", "instagram.com", "quora.com", "linkedin.com",
    "wikipedia.org", "play.google.com", "apps.apple.com", "medium.com",
    "semrush.com", "similarweb.com",
)
EXTRA_OPERATORS = ("kwikbet", "odibets", "betika", "sportpesa", "msport", "bangbet")


class Budget:
    """Counts Firecrawl credits and refuses to go over the cap."""

    def __init__(self, limit: int = MAX_CREDITS):
        self.limit, self.used = limit, 0

    def take(self, cost: int) -> bool:
        if self.used + cost > self.limit:
            return False
        self.used += cost
        return True


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def is_ignored(domain: str) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in IGNORED_DOMAINS)


def is_operator(domain: str) -> bool:
    """A bookmaker's own site: it outranks us but is not a review-content rival."""
    labels = domain.split(".")
    brands = {s.replace("-", "") for s in (*BRAND_SLUGS.values(), *EXTRA_OPERATORS)}
    return any(label.replace("-", "") in brands for label in labels[:-1])


def our_position(results: list[dict]) -> int | None:
    for i, r in enumerate(results[:TOP_N], 1):
        if domain_of(r["url"]) == OUR_DOMAIN:
            return i
    return None


def page_metrics(markdown: str) -> dict:
    """Structure of a page: length, headings, tables, FAQ questions."""
    headings = [
        re.sub(r"\[([^\]]*)\]\([^)]*\)|[*_`#\\]", r"\1", h).strip()
        for h in re.findall(r"^#{2,3}\s+(.+)$", markdown, re.M)
    ]
    headings = [h for h in headings if 3 < len(h) < 120]
    text = re.sub(r"\]\([^)]*\)", "]", markdown)
    return {
        "words": len(re.findall(r"[A-Za-z0-9’']+", text)),
        "headings": headings,
        "tables": len(re.findall(r"^\s*\|?\s*:?-{3,}:?\s*\|", markdown, re.M)),
        "questions": sum(1 for h in headings if h.endswith("?")),
    }


# Topic buckets let differently-worded headings count as the same subject.
TOPICS = {
    "How sites were rated": r"how we (rank|rate|test|chose|review)|methodology|criteria",
    "Welcome bonus terms": r"bonus|promo|free bet|wagering",
    "Payment methods": r"payment|deposit|m-?pesa|momo|airtel|opay|bank",
    "Withdrawal speed": r"withdraw|payout|cash ?out time",
    "Mobile apps": r"\bapps?\b|android|ios|apk|mobile",
    "Licensing and regulation": r"licen[cs]|regulat|legal|bclb|nlrc|gaming commission",
    "Tax on winnings": r"\btax",
    "Registration steps": r"regist|sign ?up|open(ing)? an account|how to (join|start)",
    "Live betting": r"live bet|in-?play|live stream",
    "Jackpots": r"jackpot",
    "Virtuals and crash games": r"aviator|virtual|crash game",
    "Sports and markets covered": r"market|sports|odds|football",
    "Customer support": r"support|customer (care|service)|contact",
    "Responsible gambling": r"responsib|addiction|self.?exclu",
}


def topics_of(headings: list[str]) -> set[str]:
    joined = [h.lower() for h in headings]
    return {name for name, rx in TOPICS.items() if any(re.search(rx, h) for h in joined)}


def topic_gaps(competitors: list[dict], ours: dict) -> list[str]:
    """Topics at least two ranking pages cover (or the only one) that ours lacks."""
    counts = Counter(t for c in competitors for t in topics_of(c["headings"]))
    needed = min(2, len(competitors))
    have = topics_of(ours.get("headings", []))
    return [t for t, n in counts.most_common() if n >= needed and t not in have]


def our_page_metrics(path: str) -> dict:
    """Metrics for our own page, read from the repo (no credits)."""
    index = ROOT / path / "index.html"
    if not index.exists():
        return {"words": 0, "headings": [], "tables": 0, "questions": 0, "exists": False}
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(index.read_text(errors="ignore"), "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    headings = [h.get_text(" ", strip=True) for h in soup.find_all(["h2", "h3"])]
    return {
        "words": len(soup.get_text(" ").split()),
        "headings": headings,
        "tables": len(soup.find_all("table")),
        "questions": sum(1 for h in headings if h.endswith("?")),
        "exists": True,
    }


def _post(endpoint: str, payload: dict) -> dict:
    resp = requests.post(
        f"{API}/{endpoint}",
        headers={"Authorization": f"Bearer {os.getenv('FIRECRAWL_API_KEY', '')}"},
        json=payload,
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json().get("data") or {}


def fc_search(query: str, country_code: str, budget: Budget) -> list[dict]:
    if not budget.take(SEARCH_COST):
        return []
    try:
        data = _post("search", {"query": query, "limit": TOP_N, "country": country_code})
        return [r for r in data.get("web", []) if r.get("url")]
    except requests.RequestException as e:
        print(f"    search failed [{query}]: {e}")
        return []


def fc_page(url: str, budget: Budget, cache: dict) -> dict | None:
    if url in cache:
        return cache[url]
    if not budget.take(SCRAPE_COST):
        return None
    try:
        data = _post("scrape", {"url": url, "formats": ["markdown"], "onlyMainContent": True})
        metrics = page_metrics(data.get("markdown", ""))
        cache[url] = {**metrics, "url": url} if metrics["words"] >= 200 else None
    except requests.RequestException as e:
        print(f"    scrape failed [{url}]: {e}")
        cache[url] = None
    return cache[url]


def analyse_keyword(keyword: str, page_path: str, country: dict, budget: Budget, cache: dict) -> dict | None:
    results = fc_search(keyword, country["code"], budget)
    if not results:
        return None
    rivals = [
        r for r in results
        if domain_of(r["url"]) != OUR_DOMAIN and not is_ignored(domain_of(r["url"]))
    ]
    pages = []
    for r in rivals:
        if len(pages) >= PAGES_PER_KEYWORD:
            break
        if is_operator(domain_of(r["url"])):
            continue
        page = fc_page(r["url"], budget, cache)
        if page:
            pages.append(page)
    ours = our_page_metrics(page_path)
    return {
        "keyword": keyword,
        "country": country["name"],
        "our_page": f"/{page_path}/",
        "our_position": our_position(results),
        "our": {k: ours[k] for k in ("words", "tables", "questions", "exists")},
        "results": [{"title": r.get("title", ""), "url": r["url"]} for r in results],
        "competitors": pages,
        "gaps": topic_gaps(pages, ours) if pages else [],
        "target_words": int(max((p["words"] for p in pages), default=0)),
    }


def rival_leaderboard(findings: list[dict]) -> list[tuple[str, int, float]]:
    """(domain, keywords ranked for, average position), most visible first."""
    seen: dict[str, list[int]] = defaultdict(list)
    for f in findings:
        best: dict[str, int] = {}
        for i, r in enumerate(f["results"], 1):
            d = domain_of(r["url"])
            if d != OUR_DOMAIN and not is_ignored(d) and not is_operator(d):
                best.setdefault(d, i)
        for d, pos in best.items():
            seen[d].append(pos)
    board = [(d, len(p), sum(p) / len(p)) for d, p in seen.items()]
    return sorted(board, key=lambda x: (-x[1], x[2]))[:10]


def render_report(findings: list[dict], credits: int, date: str) -> str:
    ranked = [f for f in findings if f["our_position"]]
    lines = [
        f"# Competitor report, {date}",
        "",
        f"Keywords checked: {len(findings)}. SifuFinds is in the top {TOP_N} for "
        f"{len(ranked)}. Firecrawl credits used: {credits}.",
        "",
        "## Who is winning",
        "",
        "| Site | Keywords in top 10 | Average position |",
        "|---|---|---|",
        *(f"| {d} | {n} | {avg:.1f} |" for d, n, avg in rival_leaderboard(findings)),
        "",
        "## What to change, keyword by keyword",
    ]
    for f in sorted(findings, key=lambda x: (x["our_position"] is not None, x["country"])):
        pos = f"#{f['our_position']}" if f["our_position"] else f"not in top {TOP_N}"
        lines += ["", f"### {f['keyword']} ({pos})", "",
                  f"- Our page: {f['our_page']} ({f['our']['words']} words, {f['our']['tables']} tables)"]
        if not f["our"]["exists"]:
            lines.append("- **We have no page for this.**")
        for c in f["competitors"]:
            lines.append(f"- Rival: {c['url']} ({c['words']} words, {c['tables']} tables, "
                         f"{c['questions']} questions)")
        if f["gaps"]:
            lines.append(f"- Topics they cover and we don't: {', '.join(f['gaps'])}")
    return "\n".join(lines) + "\n"


def merge_opportunities(findings: list[dict], now: str) -> int:
    """Queue keywords we don't rank for, with the topics rivals cover."""
    data = json.loads(OPPS_PATH.read_text()) if OPPS_PATH.exists() else {}
    opps = dict(data.get("opportunities", {}))
    added = 0
    for f in findings:
        entry = {
            **opps.get(f["keyword"], {}),
            "checked_at": now,
            "sifufinds_ranks": bool(f["our_position"]),
            "sifufinds_position": f["our_position"],
            "top_competitors": f["results"][:5],
            "competitor_topics": sorted({t for c in f["competitors"] for t in topics_of(c["headings"])}),
            "competitor_words": f["target_words"],
        }
        entry.setdefault("paa_questions", [])
        opps[f["keyword"]] = entry
        added += not f["our_position"]
    OPPS_PATH.write_text(json.dumps({**data, "opportunities": opps}, indent=2, ensure_ascii=False))
    return added


def build_plan(country_limit: int) -> list[tuple[str, str, dict]]:
    year = datetime.now(timezone.utc).year
    week = datetime.now(timezone.utc).isocalendar()[1]
    # The five biggest markets every week, the rest in rotation.
    core, rest = AFRICAN_COUNTRIES[:5], AFRICAN_COUNTRIES[5:]
    extra = max(0, country_limit - len(core))
    start = (week * extra) % len(rest) if rest else 0
    chosen = core[:country_limit] + (rest[start:] + rest[:start])[:extra]
    return [
        (kw.format(country=c["name"], year=year), page.format(slug=c["slug"]), c)
        for c in chosen
        for kw, page in QUERY_TEMPLATES
    ]


def run(country_limit: int, refresh: int, dry_run: bool) -> int:
    if len(os.getenv("FIRECRAWL_API_KEY", "")) < 20:
        print("FIRECRAWL_API_KEY is not set")
        return 1
    budget, cache, findings = Budget(), {}, []
    for keyword, page_path, country in build_plan(country_limit):
        print(f"  → {keyword}")
        finding = analyse_keyword(keyword, page_path, country, budget, cache)
        if finding:
            findings.append(finding)
    if not findings:
        log("competitor_spy", "run", "error", "no search results came back")
        return 1

    now = datetime.now(timezone.utc)
    date = now.date().isoformat()
    report = render_report(findings, budget.used, date)
    if dry_run:
        print(report)
        return 0

    INTEL_DIR.mkdir(exist_ok=True)
    (INTEL_DIR / f"report-{date}.md").write_text(report)
    (INTEL_DIR / "latest.json").write_text(json.dumps(findings, indent=1, ensure_ascii=False))
    added = merge_opportunities(findings, now.isoformat())
    refreshed = []
    if refresh:
        from utils.competitor_refresh import refresh_guides

        refreshed = refresh_guides(findings, refresh)
    log("competitor_spy", "run", "ok",
        f"{len(findings)} keywords, {added} gaps queued, {len(refreshed)} guides refreshed, "
        f"{budget.used} credits")
    print(f"\n✅ {len(findings)} keywords, {added} gaps queued, "
          f"{len(refreshed)} guides refreshed ({', '.join(refreshed) or 'none'}), "
          f"{budget.used} Firecrawl credits")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--countries", type=int, default=len(AFRICAN_COUNTRIES))
    parser.add_argument("--refresh", type=int, default=6)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    return run(args.countries, args.refresh, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
