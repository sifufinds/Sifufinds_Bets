#!/usr/bin/env python3
"""Daily live health check for sifufinds.com (maintenance routine).

Read-only: it only sends GET/HEAD requests to the live site and reads local
state files. It never changes the site. Results feed the daily triage and the
weekly maintenance report.

Areas covered (one section each in the output):
  technical     broken pages, 4xx/5xx, redirect chains, missing metadata, bad JSON-LD
  security      headers, TLS expiry, exposed files, spam/injection signatures,
                unknown third-party scripts, open redirects on affiliate slugs
  indexing      robots.txt, sitemaps, noindex/canonical conflicts on sitemap URLs
  seo           duplicate titles/descriptions, title/description length, H1 count
  visibility    SERP regressions recorded by agent_serp_monitor
  backlinks     outreach/backlink state recorded by agent_seo_backlinks
  ai_search     AI crawler access in robots.txt, llms.txt, Organization schema
  performance   TTFB and page weight of every checked page, last PageSpeed run
  content       thin/stale posts, queued keyword opportunities
  affiliate     every masked /<brand> redirect in .htaccess resolves to its target

Usage:
  python3 scripts/maintenance/site_health_check.py                 # daily sample
  python3 scripts/maintenance/site_health_check.py --mode full     # every sitemap URL
  python3 scripts/maintenance/site_health_check.py --baseline prev.json --out today.json --md today.md

Hostinger rate-limits bursts (transient 403/429 for every UA), so requests are
throttled and 403/429 are retried with backoff before being reported.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import html
import json
import re
import socket
import ssl
import statistics
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://sifufinds.com"
HOST = "sifufinds.com"
UA = "Mozilla/5.0 (compatible; SifuFindsHealthCheck/1.0; +https://sifufinds.com/contact/)"
TIMEOUT = 25

ALWAYS_CHECK = [
    "/", "/about/", "/contact/", "/privacy/", "/terms/", "/responsible/",
    "/tips/", "/odds/", "/casino/", "/blog/", "/countries/", "/bonuses/",
    "/guides/", "/leagues/", "/bookmakers/", "/brands/", "/press/",
    "/tools/odds-calculator/", "/tools/parlay-calculator/",
    "/best-betting-in-nigeria/", "/best-betting-in-kenya/", "/best-betting-in-ghana/",
    "/best-betting-in-south-africa/", "/best-betting-in-tanzania/", "/best-betting-in-uganda/",
]

SCRIPT_HOST_ALLOWLIST = {
    HOST, "www.googletagmanager.com", "www.google-analytics.com", "cdn.jsdelivr.net",
    "ipapi.co", "fonts.googleapis.com", "pagead2.googlesyndication.com",
}

SENSITIVE_PATHS = [
    "/.git/HEAD", "/.git/config", "/.env", "/.env.local", "/.htaccess", "/.htpasswd",
    "/.github/workflows/deploy_hostinger.yml", "/agents/python/config.py",
    "/agents/python/.env", "/supabase/config.toml", "/wp-login.php", "/wp-admin/",
    "/xmlrpc.php", "/phpinfo.php", "/info.php", "/backup.zip", "/site.zip",
    "/db.sql", "/dump.sql", "/composer.json", "/package.json", "/pyproject.toml",
    "/uv.lock", "/.DS_Store", "/server-status",
]
SENSITIVE_MARKERS = re.compile(
    r"(ref: refs/heads|\[core\]|API_KEY\s*=|SECRET|PASSWORD\s*=|<\?php|phpinfo\(|"
    r"\"dependencies\"|\[project\]|Index of /|Apache Server Status|secrets\.)", re.I)

SPAM_PATTERNS = {
    "japanese_kana": re.compile(r"[\u3040-\u30ff]{6,}"),
    "pharma_spam": re.compile(r"\b(viagra|cialis|levitra|tramadol|xanax|phentermine)\b", re.I),
    "loan_replica_spam": re.compile(r"\b(payday loans?|replica (watches|handbags)|cheap jerseys)\b", re.I),
    "obfuscated_js": re.compile(r"(eval\(function\(p,a,c,k,e|String\.fromCharCode\((\d+,){40,}|atob\(['\"][A-Za-z0-9+/=]{200,})"),
    "hidden_links": re.compile(r"<div[^>]+style=[\"'][^\"']*(display:\s*none|left:\s*-\d{3,}px)[^\"']*[\"'][^>]*>\s*(<a [^>]+>[^<]+</a>\s*){3,}", re.I),
}

AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
           "PerplexityBot", "Google-Extended", "Applebot-Extended", "CCBot", "Bingbot"]

SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


class Fetcher:
    def __init__(self, rps: float = 2.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate",
                               "Accept": "text/html,application/xhtml+xml,*/*"})
        self.min_gap = 1.0 / rps
        self.lock = threading.Lock()
        self.last = 0.0
        self.count = 0
        self.seen: set[str] = set()

    def _wait(self):
        with self.lock:
            now = time.monotonic()
            gap = self.last + self.min_gap - now
            if gap > 0:
                time.sleep(gap)
            self.last = time.monotonic()
            self.count += 1

    def get(self, url: str, method: str = "GET", redirects: bool = False, retries: int = 3):
        err = None
        self.seen.add(url)
        for attempt in range(retries + 1):
            self._wait()
            try:
                t0 = time.monotonic()
                r = self.s.request(method, url, allow_redirects=redirects, timeout=TIMEOUT, stream=True)
                ttfb = time.monotonic() - t0
                body = r.content if method == "GET" else b""
                r._ttfb = ttfb
                r._body = body
                if r.status_code in (403, 429, 503) and attempt < retries:
                    time.sleep(5 * (attempt + 1))
                    continue
                return r, None
            except requests.RequestException as e:
                err = str(e)[:200]
                time.sleep(3 * (attempt + 1))
        return None, err


class Report:
    def __init__(self):
        self.issues: list[dict] = []
        self.metrics: dict = {}

    def add(self, area, severity, title, url="", detail="", fix=""):
        key = hashlib.sha1(f"{area}|{title}|{url}".encode()).hexdigest()[:12]
        self.issues.append({"id": key, "area": area, "severity": severity, "title": title,
                            "url": url, "detail": detail[:400], "fix": fix})


def strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def sitemap_urls(f: Fetcher, rep: Report) -> list[str]:
    urls, seen = [], set()
    r, err = f.get(f"{SITE}/sitemap.xml")
    if not r or r.status_code != 200:
        rep.add("indexing", "critical", "sitemap.xml unreachable", f"{SITE}/sitemap.xml",
                err or f"HTTP {r.status_code}", "Restore sitemap.xml (gen_sitemap.py) and redeploy")
        return urls
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    try:
        root = ET.fromstring(r._body)
    except ET.ParseError as e:
        rep.add("indexing", "critical", "sitemap.xml is not valid XML", f"{SITE}/sitemap.xml", str(e))
        return urls
    children = [e.text.strip() for e in root.findall("s:sitemap/s:loc", ns)] or [f"{SITE}/sitemap.xml"]
    stale_cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=14)
    for child in children:
        cr, err = f.get(child) if child != f"{SITE}/sitemap.xml" else (r, None)
        if not cr or cr.status_code != 200:
            rep.add("indexing", "high", "Child sitemap unreachable", child, err or f"HTTP {cr.status_code}")
            continue
        try:
            croot = ET.fromstring(cr._body)
        except ET.ParseError as e:
            rep.add("indexing", "high", "Child sitemap is not valid XML", child, str(e))
            continue
        newest = None
        for u in croot.findall("s:url", ns):
            loc = (u.findtext("s:loc", default="", namespaces=ns) or "").strip()
            lm = (u.findtext("s:lastmod", default="", namespaces=ns) or "").strip()
            if lm:
                try:
                    d = dt.datetime.fromisoformat(lm.replace("Z", "+00:00"))
                    d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
                    newest = max(newest, d) if newest else d
                except ValueError:
                    pass
            if not loc:
                continue
            if urlparse(loc).netloc not in (HOST, f"www.{HOST}"):
                rep.add("indexing", "high", "Sitemap lists off-site URL", loc, f"in {child}")
                continue
            if loc in seen:
                continue
            seen.add(loc)
            urls.append(loc)
        if child.endswith("sitemap-blog.xml") and newest and newest < stale_cut:
            rep.add("indexing", "medium", "Blog sitemap has no lastmod in 14 days", child,
                    f"newest lastmod {newest.date()}", "Check gen_sitemap.py runs in deploy")
    rep.metrics["sitemap_urls"] = len(urls)
    return urls


def was_rechecked(issue: dict, fetched: set) -> bool:
    u = issue.get("url") or ""
    return not u.startswith("http") or u in fetched


def pick_urls(all_urls: list[str], mode: str, sample: int) -> list[str]:
    core = [SITE + p for p in ALWAYS_CHECK]
    if mode == "full" or len(all_urls) <= sample:
        rest = all_urls
    else:
        # rotate through the whole sitemap: a different slice each day, full coverage every N days
        days = max(1, -(-len(all_urls) // sample))
        idx = dt.date.today().toordinal() % days
        ordered = sorted(all_urls)
        rest = ordered[idx::days]
    out, seen = [], set()
    for u in core + rest:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def check_page(f: Fetcher, url: str) -> dict:
    r, err = f.get(url)
    res = {"url": url, "error": err}
    if r is None:
        return res
    hops = []
    cur = r
    while cur is not None and cur.status_code in (301, 302, 303, 307, 308) and len(hops) < 6:
        loc = urljoin(cur.url, cur.headers.get("Location", ""))
        hops.append((cur.status_code, loc))
        if urlparse(loc).netloc not in (HOST, f"www.{HOST}"):
            cur = None
            break
        cur, err = f.get(loc)
    res["hops"] = hops
    if cur is None:
        return res
    body = cur._body.decode("utf-8", "replace")
    res.update({
        "status": cur.status_code, "final": cur.url, "ttfb": round(cur._ttfb, 3),
        "bytes": len(cur._body), "xrobots": cur.headers.get("X-Robots-Tag", ""),
        "ctype": cur.headers.get("Content-Type", ""),
    })
    if "html" not in res["ctype"]:
        return res
    head = body[: body.lower().find("</head>") + 7] if "</head>" in body.lower() else body[:20000]
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    res["title"] = strip_tags(m.group(1)) if m else ""
    m = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=(["\'])(.*?)\1', head, re.I | re.S) or \
        re.search(r'<meta[^>]+content=(["\'])(.*?)\1[^>]*name=["\']description["\']', head, re.I | re.S)
    res["desc"] = html.unescape(m.group(2)).strip() if m else ""
    m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', head, re.I) or \
        re.search(r'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']', head, re.I)
    res["canonical"] = m.group(1).strip() if m else ""
    m = re.search(r'<meta[^>]+name=["\']robots["\'][^>]*content=["\']([^"\']*)', head, re.I)
    res["robots"] = (m.group(1) if m else "").lower()
    res["h1"] = len(re.findall(r"<h1[\s>]", body, re.I))
    bad_ld = 0
    for blk in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', body, re.S | re.I):
        try:
            json.loads(blk)
        except ValueError:
            bad_ld += 1
    res["bad_jsonld"] = bad_ld
    res["has_org_schema"] = '"Organization"' in body
    res["script_hosts"] = sorted({urlparse(urljoin(url, s)).netloc for s in
                                  re.findall(r'<script[^>]+src=["\']([^"\']+)', body, re.I)} - {""})
    res["iframes"] = sorted({urlparse(urljoin(url, s)).netloc for s in
                             re.findall(r'<iframe[^>]+src=["\']([^"\']+)', body, re.I)} - {""})
    res["mixed"] = len(re.findall(r'<(?:script|img|iframe|link)[^>]+(?:src|href)=["\']http://', body, re.I))
    refresh = re.search(r'<meta[^>]+http-equiv=["\']refresh["\'][^>]*url=([^"\'>]+)', head, re.I)
    res["meta_refresh"] = refresh.group(1).strip() if refresh else ""
    text = strip_tags(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S | re.I))
    res["words"] = len(text.split())
    res["spam"] = [k for k, p in SPAM_PATTERNS.items() if p.search(body)]
    res["links"] = sorted({urljoin(cur.url, h).split("#")[0] for h in re.findall(r'<a[^>]+href=["\']([^"\'#][^"\']*)', re.sub(r'(?is)<script\b.*?</script>', '', body), re.I)
                            if not re.search(r'\$\{|\$\d|\{\{', h)
                           if not h.startswith(("mailto:", "tel:", "javascript:", "${", "whatsapp:"))})
    return res


def analyse_pages(pages: list[dict], sitemap_set: set, rep: Report):
    titles, descs = {}, {}
    ttfbs, sizes = [], []
    for p in pages:
        u = p["url"]
        if p.get("error") and "status" not in p:
            rep.add("technical", "high", "Page unreachable", u, p["error"], "Check hosting / page exists")
            continue
        if "status" not in p:
            continue
        st = p["status"]
        in_sitemap = u in sitemap_set
        if st >= 500:
            rep.add("technical", "critical", f"Server error {st}", u, "", "Inspect server logs / last deploy")
        elif st == 404 or st == 410:
            rep.add("technical", "high" if in_sitemap else "medium", f"Page returns {st}", u,
                    "listed in sitemap" if in_sitemap else "", "Restore page or 301 it and drop from sitemap")
        elif st in (403, 429):
            rep.add("technical", "medium", f"Page returns {st} after retries", u,
                    "Hostinger bot protection or rate limit", "Confirm with GSC URL Inspection")
        elif st >= 400:
            rep.add("technical", "high", f"Page returns {st}", u)
        if p.get("hops"):
            if in_sitemap:
                rep.add("indexing", "medium", "Sitemap URL redirects", u, f"-> {p['hops'][-1][1]}",
                        "List the final URL in the sitemap")
            if len(p["hops"]) > 1:
                rep.add("technical", "low", "Redirect chain", u, " -> ".join(h[1] for h in p["hops"]))
        if st != 200 or "html" not in p.get("ctype", ""):
            continue
        ttfbs.append(p["ttfb"])
        sizes.append(p["bytes"])
        if p["ttfb"] > 2.5:
            rep.add("performance", "medium", "Slow server response (TTFB > 2.5s)", u, f"{p['ttfb']}s")
        if p["bytes"] > 600_000:
            rep.add("performance", "low", "Heavy HTML document (>600 KB)", u, f"{p['bytes']//1024} KB")
        noindex = "noindex" in p["robots"] or "noindex" in p["xrobots"].lower()
        if noindex and in_sitemap:
            rep.add("indexing", "high", "Sitemap URL is noindex", u, p["robots"] or p["xrobots"],
                    "Remove noindex or drop URL from sitemap")
        can = p["canonical"]
        if not can:
            rep.add("seo", "medium", "Missing canonical", u)
        elif in_sitemap and can.rstrip("/") != p["final"].rstrip("/"):
            rep.add("indexing", "medium", "Canonical points elsewhere", u, f"canonical={can}",
                    "Sitemap should only list self-canonical URLs")
        if not p["title"]:
            rep.add("seo", "high", "Missing <title>", u)
        elif len(p["title"]) > 65:
            rep.add("seo", "low", "Title longer than 65 chars", u, f"{len(p['title'])}: {p['title']}")
        if not p["desc"]:
            rep.add("seo", "medium", "Missing meta description", u)
        elif len(p["desc"]) > 165:
            rep.add("seo", "low", "Meta description longer than 165 chars", u, str(len(p["desc"])))
        if p["h1"] != 1:
            rep.add("seo", "low", f"Page has {p['h1']} <h1> tags", u)
        if p["bad_jsonld"]:
            rep.add("technical", "high", "Invalid JSON-LD block", u, f"{p['bad_jsonld']} block(s)",
                    "Generator must build JSON-LD with json.dumps()")
        if p["title"] and not noindex:
            titles.setdefault(p["title"], []).append(u)
        if p["desc"] and not noindex:
            descs.setdefault(p["desc"], []).append(u)
        for k in p["spam"]:
            rep.add("security", "critical", f"Spam/injection signature: {k}", u, "",
                    "Back up the file, inspect the source in the repo and on Hostinger, then remove")
        unknown = [h for h in p["script_hosts"] if h not in SCRIPT_HOST_ALLOWLIST]
        if unknown:
            rep.add("security", "high", "Script from unrecognised host", u, ", ".join(unknown),
                    "Confirm the script is intentional; add to allowlist or remove")
        if p["mixed"]:
            rep.add("security", "low", "Mixed content (http:// asset)", u, f"{p['mixed']} asset(s)")
        if p["meta_refresh"] and urlparse(p["meta_refresh"]).netloc not in ("", HOST):
            rep.add("security", "critical", "Meta refresh to external site", u, p["meta_refresh"])
    for t, us in titles.items():
        if len(us) > 1:
            rep.add("seo", "low", "Duplicate title", us[0], f"{len(us)} pages: {t[:80]}")
    for d, us in descs.items():
        if len(us) > 1:
            rep.add("seo", "low", "Duplicate meta description", us[0], f"{len(us)} pages")
    if ttfbs:
        ttfbs.sort()
        rep.metrics["perf"] = {
            "pages": len(ttfbs), "ttfb_p50": round(statistics.median(ttfbs), 3),
            "ttfb_p95": round(ttfbs[int(len(ttfbs) * 0.95) - 1 if len(ttfbs) > 1 else 0], 3),
            "html_kb_p50": round(statistics.median(sizes) / 1024, 1),
        }


def check_links(f: Fetcher, pages: list[dict], checked: set, rep: Report, limit: int):
    targets = {}
    for p in pages:
        for l in p.get("links", []):
            pu = urlparse(l)
            if pu.netloc in (HOST, f"www.{HOST}") and l not in checked and not pu.query:
                targets.setdefault(l, p["url"])
    ordered = sorted(targets.items())
    if len(ordered) > limit:
        # rotate the window daily so every target gets checked over successive runs
        start = (dt.date.today().toordinal() * limit) % len(ordered)
        ordered = (ordered[start:] + ordered[:start])[:limit]
    targets = dict(ordered)
    rep.metrics["internal_links_checked"] = len(targets)

    def one(item):
        l, src = item
        cur = l
        for _ in range(5):  # follow same-host redirects only; off-site targets (affiliates) are checked elsewhere
            r, err = f.get(cur, method="HEAD", retries=2)
            if r is not None and r.status_code == 405:
                r, err = f.get(cur, retries=2)
            if r is None or r.status_code not in (301, 302, 303, 307, 308):
                break
            nxt = urljoin(cur, r.headers.get("Location", ""))
            cur = nxt
            if urlparse(nxt).netloc.lower() not in (HOST, "www." + HOST):
                break
        return l, src, (r.status_code if r is not None else None), err, cur

    with cf.ThreadPoolExecutor(4) as ex:
        for l, src, st, err, final in ex.map(one, targets.items()):
            if st is None:
                rep.add("technical", "medium", "Internal link unreachable", l, f"linked from {src}: {err}")
            elif st >= 400 and st not in (403, 429):
                rep.add("technical", "high", f"Broken internal link ({st})", l, f"linked from {src}",
                        "Fix the link in the generator/template or add a 301")
            elif final and urlparse(final).netloc not in (HOST, f"www.{HOST}", ""):
                if not any(l.rstrip("/").endswith("/" + s) for s in AFFILIATE_SLUGS):
                    rep.add("security", "medium", "Internal link redirects off-site", l, f"-> {final}")


AFFILIATE_SLUGS: list[str] = []


def check_affiliates(f: Fetcher, rep: Report):
    ht = (ROOT / ".htaccess").read_text(encoding="utf-8", errors="replace")
    rules = re.findall(r'^RewriteRule \^([a-z0-9-]+)/\?\$\s+"?(https?://[^"\s]+)"?\s+\[R=301', ht, re.M)
    AFFILIATE_SLUGS.extend(s for s, _ in rules)
    ok = bad = 0
    for slug, target in rules:
        url = f"{SITE}/{slug}"
        r, err = f.get(url, method="HEAD", retries=2)
        loc = r.headers.get("Location", "") if r is not None else ""
        if r is None:
            rep.add("affiliate", "medium", "Affiliate redirect unreachable", url, err)
            bad += 1
            continue
        if r.status_code not in (301, 302, 307, 308):
            rep.add("affiliate", "high", f"Affiliate slug returns {r.status_code} instead of redirect", url,
                    f"expected -> {urlparse(target).netloc}", "Check .htaccess deployed matches repo")
            bad += 1
            continue
        if loc.rstrip("/") != target.rstrip("/"):
            sev = "critical" if urlparse(loc).netloc != urlparse(target).netloc else "medium"
            rep.add("affiliate", sev, "Affiliate redirect target differs from repo .htaccess", url,
                    f"live={loc[:120]} repo={target[:120]}",
                    "Possible tampering or stale deploy: compare live .htaccess with repo")
            bad += 1
            continue
        ok += 1
        # destination reachability (trackers often block bots, so only flag DNS/connection failures)
        dr, derr = f.get(target, method="GET", redirects=True, retries=1)
        if dr is None and derr and ("Name or service" in derr or "NameResolution" in derr or "Failed to resolve" in derr):
            rep.add("affiliate", "high", "Affiliate destination domain does not resolve", url,
                    f"{urlparse(target).netloc}: {derr[:120]}", "Get a fresh tracking link from the affiliate manager")
        elif dr is not None and dr.status_code == 404:
            rep.add("affiliate", "medium", "Affiliate destination returns 404", url, dr.url[:150])
    # open-redirect probe on one slug: query params must not change the destination
    if rules:
        slug, target = rules[0]
        r, _ = f.get(f"{SITE}/{slug}?url=https://example.org/&next=https://example.org/", method="HEAD", retries=1)
        if r is not None and "example.org" in r.headers.get("Location", ""):
            rep.add("security", "critical", "Open redirect via affiliate slug", f"{SITE}/{slug}",
                    "query string controls redirect target")
    rep.metrics["affiliate_redirects"] = {"total": len(rules), "ok": ok, "problems": bad}


def check_security(f: Fetcher, rep: Report):
    r, err = f.get(SITE + "/")
    if r is not None:
        h = {k.lower(): v for k, v in r.headers.items()}
        need = {"strict-transport-security": "high", "content-security-policy": "medium",
                "x-content-type-options": "medium", "x-frame-options": "low", "referrer-policy": "low"}
        for k, sev in need.items():
            if k not in h:
                rep.add("security", sev, f"Missing security header {k}", SITE + "/", "", "Add header in .htaccess")
        csp = h.get("content-security-policy", "")
        rep.metrics["csp_unsafe_inline"] = "'unsafe-inline'" in csp
        for k in ("x-powered-by", "server"):
            if k in h and re.search(r"\d+\.\d+", h[k]):
                rep.add("security", "low", f"{k} header leaks version", SITE + "/", h[k])
    for variant in ("http://sifufinds.com/", "http://www.sifufinds.com/", "https://www.sifufinds.com/"):
        hops, cur, err = [], variant, ""
        for _ in range(5):
            vr, err = f.get(cur, method="HEAD")
            if vr is None or vr.status_code not in (301, 302, 307, 308):
                break
            cur = urljoin(cur, vr.headers.get("Location", ""))
            hops.append((vr.status_code, cur))
        if not hops or not cur.startswith(SITE + "/"):
            rep.add("security", "medium", "Host/HTTPS variant does not redirect to https://sifufinds.com", variant,
                    err or f"chain: {hops}")
        elif any(c in (302, 307) for c, _ in hops):
            rep.add("seo", "low", "Host variant uses a temporary redirect", variant, f"chain: {hops}",
                    "Use 301 in .htaccess")
        elif len(hops) > 2:
            rep.add("seo", "low", "Host variant redirect chain longer than 2 hops", variant, f"chain: {hops}")
    f.seen.add(SITE)  # TLS probe re-checks SITE-level alerts even though it bypasses the fetcher
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((HOST, 443), timeout=15) as sock:
            with ctx.wrap_socket(sock, server_hostname=HOST) as ss:
                cert = ss.getpeercert()
                proto = ss.version()
        exp = dt.datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=dt.timezone.utc)
        days = (exp - dt.datetime.now(dt.timezone.utc)).days
        rep.metrics["tls"] = {"expires_in_days": days, "protocol": proto}
        if days < 7:
            rep.add("security", "critical", "TLS certificate expires within 7 days", SITE, f"{days} days")
        elif days < 20:
            rep.add("security", "medium", "TLS certificate expires within 20 days", SITE, f"{days} days",
                    "Hostinger auto-renews; verify renewal in hPanel if this persists")
    except Exception as e:  # noqa: BLE001
        rep.add("security", "critical", "TLS handshake failed", SITE, str(e)[:200])
    exposed = 0
    for p in SENSITIVE_PATHS:
        sr, _ = f.get(SITE + p, retries=1)
        if sr is not None and sr.status_code == 200:
            body = sr._body[:5000].decode("utf-8", "replace")
            if SENSITIVE_MARKERS.search(body) and "<html" not in body[:500].lower():
                exposed += 1
                rep.add("security", "critical", "Sensitive file publicly readable", SITE + p, "",
                        "Block via .htaccess / exclude from deploy, rotate any secret it contains")
    rep.metrics["sensitive_paths_checked"] = len(SENSITIVE_PATHS)


def parse_robots(txt: str) -> dict[str, list[tuple[str, str]]]:
    groups, agents, last_rule = {}, [], False
    for line in txt.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if last_rule:
                agents, last_rule = [], False
            agents.append(v.lower())
            groups.setdefault(v.lower(), [])
        elif k in ("allow", "disallow"):
            last_rule = True
            for a in agents:
                groups[a].append((k, v))
    return groups


def check_robots_ai(f: Fetcher, rep: Report, pages: list[dict]):
    r, err = f.get(SITE + "/robots.txt")
    if r is None or r.status_code != 200:
        rep.add("indexing", "critical", "robots.txt unreachable", SITE + "/robots.txt", err or f"HTTP {r.status_code}")
        return
    txt = r._body.decode("utf-8", "replace")
    groups = parse_robots(txt)
    for ua in ("*", "googlebot", "bingbot"):
        if ("disallow", "/") in groups.get(ua, []):
            rep.add("indexing", "critical", f"robots.txt blocks entire site for {ua}", SITE + "/robots.txt")
    if "sitemap:" not in txt.lower():
        rep.add("indexing", "medium", "robots.txt has no Sitemap: line", SITE + "/robots.txt")
    ai = {}
    for bot in AI_BOTS:
        rules = groups.get(bot.lower(), groups.get("*", []))
        ai[bot] = "blocked" if ("disallow", "/") in rules else "allowed"
        if ai[bot] == "blocked" and bot in ("OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "Bingbot"):
            rep.add("ai_search", "high", f"robots.txt blocks {bot} (AI search citations)", SITE + "/robots.txt")
    rep.metrics["ai_crawlers"] = ai
    for path in ("/llms.txt", "/llms-full.txt"):
        lr, _ = f.get(SITE + path, method="HEAD")
        if lr is None or lr.status_code != 200:
            rep.add("ai_search", "medium", f"{path} not reachable", SITE + path)
    home = next((p for p in pages if p["url"] == SITE + "/"), None)
    if home and home.get("status") == 200 and not home.get("has_org_schema"):
        rep.add("ai_search", "medium", "Homepage has no Organization schema", SITE + "/")


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def check_local_state(rep: Report):
    week_ago = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)
    regs = load_json(ROOT / "agents/python/serp_regressions.json", [])
    recent = []
    for x in regs if isinstance(regs, list) else []:
        try:
            d = dt.datetime.fromisoformat(x.get("detected_at", "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if d >= week_ago:
            recent.append(x)
    for x in recent[-15:]:
        new = x.get("new_position")
        rep.add("visibility", "medium" if new is None else "low",
                f"Ranking drop: '{x.get('keyword')}'", "",
                f"{x.get('prior_position')} -> {new if new is not None else 'not in top results'} ({x.get('detected_at','')[:10]})",
                "Refresh the target page content/title; check competitors in the SERP")
    rep.metrics["serp_regressions_7d"] = len(recent)

    perf = load_json(ROOT / "performance-report.json", {})
    rep.metrics["pagespeed_last_run"] = {"critical": perf.get("critical"), "warnings": perf.get("warnings")}
    if any(i.get("page") == "ALL_PAGES" for i in perf.get("issues", [])):
        rep.add("performance", "medium", "PageSpeed monitor returned no data", "",
                "performance_check.yml is rate-limited (no PAGESPEED_API_KEY secret)",
                "Add a free PAGESPEED_API_KEY GitHub secret")
    for i in perf.get("issues", []):
        if i.get("severity") == "CRITICAL" and i.get("page") != "ALL_PAGES":
            rep.add("performance", "high", f"Core Web Vitals: {i.get('page')}", "", i.get("detail", ""))

    bl = load_json(ROOT / "agents/python/backlink_state.json", {})
    opp = load_json(ROOT / "agents/python/backlink_opportunities.json", [])
    rep.metrics["backlinks"] = {
        "outreach_state_keys": len(bl) if isinstance(bl, (dict, list)) else 0,
        "opportunities_tracked": len(opp) if isinstance(opp, (dict, list)) else 0,
        "note": "No referring-domain data source configured (needs GSC Links export or Ahrefs/Semrush/Moz API)",
    }

    posts = load_json(ROOT / "blog/posts.json", [])
    posts = posts if isinstance(posts, list) else posts.get("posts", [])
    thin, stale = 0, 0
    cut = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    for p in posts:
        body = p.get("content") or p.get("body") or ""
        if body and len(body.split()) < 600:
            thin += 1
        d = str(p.get("updated_at") or p.get("updated") or p.get("dateModified")
                or p.get("published_at") or p.get("date") or "")
        if d and d[:10] < cut:
            stale += 1
    kw = load_json(ROOT / "agents/python/keyword_opportunities.json", [])
    kw_list = kw if isinstance(kw, list) else kw.get("opportunities", []) if isinstance(kw, dict) else []
    if isinstance(kw_list, dict):
        kw_list = [{"keyword": k, **(v if isinstance(v, dict) else {})} for k, v in kw_list.items()
                   if not (isinstance(v, dict) and v.get("sifufinds_ranks"))]
    rep.metrics["content"] = {"posts": len(posts), "thin_under_600_words": thin,
                              "not_updated_180d": stale, "keyword_opportunities": len(kw_list),
                              "top_keyword_opportunities": [
                                  (k.get("keyword") or k.get("query") or str(k))[:80] if isinstance(k, dict) else str(k)[:80]
                                  for k in kw_list[:10]]}
    if thin:
        rep.add("content", "low", f"{thin} blog posts under 600 words", "", "", "agent_content_backfill.py expands these")
    if stale:
        rep.add("content", "info", f"{stale} blog posts not updated in 180 days", "", "", "Refresh evergreen posts with traffic")


def to_markdown(data: dict) -> str:
    m = data["metrics"]
    lines = [f"# SifuFinds daily health check — {data['date']}", "",
             f"Mode: {data['mode']} · pages checked: {m.get('pages_checked')} of {m.get('sitemap_urls')} sitemap URLs · "
             f"requests: {m.get('requests')} · runtime: {m.get('runtime_s')}s", ""]
    sc = data["severity_counts"]
    lines.append("| Critical | High | Medium | Low | Info |")
    lines.append("|---|---|---|---|---|")
    lines.append(f"| {sc.get('critical',0)} | {sc.get('high',0)} | {sc.get('medium',0)} | {sc.get('low',0)} | {sc.get('info',0)} |")
    lines.append("")
    if data.get("new_issue_ids") is not None:
        lines.append(f"New since baseline: {len(data['new_issue_ids'])} · resolved since baseline: {len(data['resolved'])}")
        lines.append("")
    lines += ["## Key metrics", "```json", json.dumps({k: v for k, v in m.items() if k not in ("pages_checked",)}, indent=2), "```", ""]
    by_area: dict[str, list] = {}
    for i in data["issues"]:
        by_area.setdefault(i["area"], []).append(i)
    for area in ["security", "technical", "indexing", "affiliate", "seo", "performance", "ai_search", "visibility", "content", "backlinks"]:
        items = by_area.get(area, [])
        lines.append(f"## {area} ({len(items)})")
        if not items:
            lines += ["No issues.", ""]
            continue
        lines += ["| Sev | Issue | URL | Detail | Fix |", "|---|---|---|---|---|"]
        for i in items[:60]:
            new = " (new)" if i["id"] in set(data.get("new_issue_ids") or []) else ""
            cell = lambda s: (s or "").replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {i['severity']} | {cell(i['title'])}{new} | {cell(i['url'])} | {cell(i['detail'])} | {cell(i['fix'])} |")
        if len(items) > 60:
            lines.append(f"| … | {len(items) - 60} more in JSON | | | |")
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["daily", "full"], default="daily")
    ap.add_argument("--sample", type=int, default=450, help="sitemap URLs per daily run (rotates)")
    ap.add_argument("--link-limit", type=int, default=400)
    ap.add_argument("--rps", type=float, default=2.0)
    ap.add_argument("--baseline", type=Path, help="previous run JSON, to mark new/resolved issues")
    ap.add_argument("--out", type=Path, default=Path("site-health.json"))
    ap.add_argument("--md", type=Path, default=Path("site-health.md"))
    a = ap.parse_args()

    t0 = time.monotonic()
    f, rep = Fetcher(a.rps), Report()
    all_urls = sitemap_urls(f, rep)
    urls = pick_urls(all_urls, a.mode, a.sample)
    with cf.ThreadPoolExecutor(4) as ex:
        pages = list(ex.map(lambda u: check_page(f, u), urls))
    sitemap_set = set(all_urls)
    steps = [("analyse_pages", lambda: analyse_pages(pages, sitemap_set, rep)),
             ("affiliates", lambda: check_affiliates(f, rep)),
             ("links", lambda: check_links(f, pages, set(urls), rep, a.link_limit)),
             ("security", lambda: check_security(f, rep)),
             ("robots_ai", lambda: check_robots_ai(f, rep, pages)),
             ("local_state", lambda: check_local_state(rep))]
    for name, step in steps:
        try:
            step()
        except Exception as e:  # noqa: BLE001 - one broken check must not lose the whole run
            rep.add("monitoring", "medium", f"Health-check step '{name}' crashed", "", repr(e)[:300],
                    "Fix scripts/maintenance/site_health_check.py")

    rep.issues.sort(key=lambda i: (SEV_ORDER[i["severity"]], i["area"], i["title"], i["url"]))
    counts = {}
    for i in rep.issues:
        counts[i["severity"]] = counts.get(i["severity"], 0) + 1
    rep.metrics.update({"pages_checked": len(urls), "requests": f.count,
                        "runtime_s": round(time.monotonic() - t0)})
    data = {"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "mode": a.mode,
            "severity_counts": counts, "metrics": rep.metrics, "issues": rep.issues,
            "new_issue_ids": None, "resolved": [], "checked_urls": sorted(f.seen)}
    if a.baseline and a.baseline.exists():
        base = load_json(a.baseline, {})
        old = {i["id"]: i for i in base.get("issues", [])}
        cur = {i["id"] for i in rep.issues}
        data["new_issue_ids"] = [i for i in cur if i not in old]
        # an old issue only counts as resolved if its URL was re-fetched this run
        data["resolved"] = [o for k, o in old.items() if k not in cur and was_rechecked(o, f.seen)]
    a.out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    a.md.write_text(to_markdown(data), encoding="utf-8")
    print(f"pages={len(urls)} requests={f.count} runtime={rep.metrics['runtime_s']}s severities={counts}")
    for i in rep.issues:
        if i["severity"] in ("critical", "high"):
            print(f"  [{i['severity']}] {i['area']}: {i['title']} {i['url']} {i['detail'][:120]}")


if __name__ == "__main__":
    main()
