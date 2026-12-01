#!/usr/bin/env python3
"""Build the weekly maintenance report from the last 7 daily health-check JSONs.

Usage:
  python3 scripts/maintenance/weekly_report.py --daily-dir ../sifufinds-ops/daily \
      --out ../sifufinds-ops/weekly/2026-W49.md [--fixes fixes.md]

--fixes is an optional Markdown file (written by the reviewing session) listing
what was fixed this week; it is embedded verbatim. Merged PRs and fix commits on
main in the last 7 days are listed automatically from git.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEV = ["critical", "high", "medium", "low", "info"]


def load_runs(d: Path, days: int) -> list[dict]:
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    runs = []
    for p in sorted(d.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            when = dt.datetime.fromisoformat(data["date"])
        except Exception:  # noqa: BLE001
            continue
        if when >= cut:
            data["_file"] = p.name
            runs.append(data)
    return sorted(runs, key=lambda r: r["date"])


def git_fixes(days: int) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", f"--since={days} days ago", "--no-merges", "--format=%h %ad %s",
             "--date=short", "-E", "--grep=^(fix|security|perf|seo)(\\(|:)", "origin/main"],
            capture_output=True, text=True, timeout=60).stdout
        return [l for l in out.splitlines() if l.strip()][:40]
    except Exception:  # noqa: BLE001
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily-dir", type=Path, required=True)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--fixes", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    runs = load_runs(a.daily_dir, a.days)
    lines = [f"# SifuFinds weekly maintenance report — week ending {dt.date.today().isoformat()}", ""]
    if not runs:
        lines.append(f"No daily health-check runs found in {a.daily_dir} for the last {a.days} days.")
        a.out.write_text("\n".join(lines), encoding="utf-8")
        return
    first, last = runs[0], runs[-1]
    seen_first = {i["id"] for i in first["issues"]}
    all_issues: dict[str, dict] = {}
    for r in runs:
        for i in r["issues"]:
            all_issues.setdefault(i["id"], i)
    open_now = {i["id"]: i for i in last["issues"]}
    discovered = [i for k, i in all_issues.items() if k not in seen_first]
    rechecked = set(last.get("checked_urls", []))

    def verified(i):
        u = i.get("url") or ""
        return not u.startswith("http") or u in rechecked

    gone = [i for k, i in all_issues.items() if k not in open_now]
    resolved = [i for i in gone if verified(i)]
    unverified = [i for i in gone if not verified(i) and i["severity"] in ("critical", "high")]

    lines += [f"Daily runs this week: {len(runs)} ({first['_file']} → {last['_file']})", "",
              "## Open issues by severity", "", "| Severity | Start of week | Now |", "|---|---|---|"]
    for s in SEV:
        lines.append(f"| {s} | {first['severity_counts'].get(s, 0)} | {last['severity_counts'].get(s, 0)} |")

    def metric(r, *path):
        cur = r.get("metrics", {})
        for p in path:
            cur = cur.get(p, {}) if isinstance(cur, dict) else {}
        return cur if cur != {} else "—"

    lines += ["", "## Key metrics (start → now)", "", "| Metric | Start | Now |", "|---|---|---|"]
    for label, path in [("Sitemap URLs", ("sitemap_urls",)), ("TTFB p50 (s)", ("perf", "ttfb_p50")),
                        ("TTFB p95 (s)", ("perf", "ttfb_p95")), ("HTML size p50 (KB)", ("perf", "html_kb_p50")),
                        ("Affiliate redirects OK", ("affiliate_redirects", "ok")),
                        ("Affiliate redirect problems", ("affiliate_redirects", "problems")),
                        ("TLS days to expiry", ("tls", "expires_in_days")),
                        ("SERP regressions (7d)", ("serp_regressions_7d",)),
                        ("Blog posts", ("content", "posts")), ("Thin posts (<600 words)", ("content", "thin_under_600_words"))]:
        lines.append(f"| {label} | {metric(first, *path)} | {metric(last, *path)} |")

    def table(items, limit=40):
        if not items:
            return ["None.", ""]
        out = ["| Sev | Area | Issue | URL |", "|---|---|---|---|"]
        for i in sorted(items, key=lambda x: SEV.index(x["severity"]))[:limit]:
            out.append(f"| {i['severity']} | {i['area']} | {i['title']} | {i['url']} |")
        if len(items) > limit:
            out.append(f"| | | {len(items) - limit} more | |")
        return out + [""]

    lines += ["", "## Discovered this week", ""] + table(discovered)
    lines += ["## Resolved this week", ""] + table(resolved)
    lines += ["## Fixed this week", ""]
    if a.fixes and a.fixes.exists():
        lines += [a.fixes.read_text(encoding="utf-8").strip(), ""]
    fixes = git_fixes(a.days)
    lines += ["Fix commits on Sifufinds_Bets main:", ""] + ([f"- {f}" for f in fixes] or ["- none"]) + [""]
    attention = [i for i in open_now.values() if i["severity"] in ("critical", "high")] + unverified
    lines += ["## Needs attention", "", "(includes earlier high/critical issues whose URL was not re-checked since)", ""]
    lines += table(attention, 60)
    content = last.get("metrics", {}).get("content", {})
    if content.get("top_keyword_opportunities"):
        lines += ["## Content opportunities (from keyword research queue)", ""]
        lines += [f"- {k}" for k in content["top_keyword_opportunities"]] + [""]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
