#!/usr/bin/env python3
"""Turn a week of Search Console data into a Markdown report.

The data is exported by whoever runs the report (see docs/WEEKLY-REPORT.md), so
this needs no API key. Input JSON keys: start, end, current_daily,
previous_daily, pages, previous_pages, queries, inspections. Rows use the Search
Console shape: {"keys": [...], "clicks": n, "impressions": n, "position": n}.

Usage: weekly_seo_report.py DATA.json [--out docs/seo-reports/YYYY-MM-DD.md]
"""
import argparse
import json
from pathlib import Path

SITE = "https://sifufinds.com"


def totals(rows: list[dict]) -> dict:
    clicks = sum(r["clicks"] for r in rows)
    impressions = sum(r["impressions"] for r in rows)
    weighted = sum(r.get("position", 0) * r["impressions"] for r in rows)
    return {"clicks": clicks, "impressions": impressions,
            "ctr": clicks / impressions if impressions else 0.0,
            "position": weighted / impressions if impressions else 0.0}


def path(url: str) -> str:
    return url.replace(SITE, "") or "/"


def table(head: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return ["None recorded this week."]
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(str(c) for c in row) + " |" for row in rows)]


def page_rows(pages: list[dict], previous: list[dict]) -> list[list]:
    before = {r["keys"][0]: r for r in previous}
    ordered = sorted(pages, key=lambda r: (-r["clicks"], -r["impressions"]))
    return [[path(r["keys"][0]), r["clicks"], r["impressions"],
             r["impressions"] - before.get(r["keys"][0], {}).get("impressions", 0),
             f"{r['clicks'] / r['impressions']:.0%}" if r["impressions"] else "0%",
             f"{r.get('position', 0):.1f}"] for r in ordered]


def build(data: dict) -> str:
    now, before = totals(data["current_daily"]), totals(data["previous_daily"])
    summary = [["Clicks", now["clicks"], before["clicks"]],
               ["Impressions", now["impressions"], before["impressions"]],
               ["CTR", f"{now['ctr']:.1%}", f"{before['ctr']:.1%}"],
               ["Average position", f"{now['position']:.1f}", f"{before['position']:.1f}"]]
    pages, previous = data["pages"], data.get("previous_pages", [])
    articles = [r for r in pages if path(r["keys"][0]).startswith("/blog/") and path(r["keys"][0]) != "/blog/"]
    inspections = data.get("inspections", [])
    indexed = sum(i["coverageState"].endswith("indexed") and "not indexed" not in i["coverageState"]
                  for i in inspections)
    headings = ["Page", "Clicks", "Impressions", "Change", "CTR", "Position"]
    lines = [
        f"# SifuFinds weekly SEO report: {data['start']} to {data['end']}", "",
        "## Site totals", "", *table(["Measure", "This week", "Week before"], summary), "",
        "## Articles", "", *table(headings, page_rows(articles, previous)), "",
        "## All pages with data", "", *table(headings, page_rows(pages, previous)[:25]), "",
        "## Queries", "",
        *table(["Query", "Clicks", "Impressions", "Position"],
               [[r["keys"][0], r["clicks"], r["impressions"], f"{r.get('position', 0):.1f}"]
                for r in sorted(data.get("queries", []), key=lambda r: -r["impressions"])[:25]]), "",
        "## Index status of priority pages", "",
        f"{indexed} of {len(inspections)} checked pages are indexed. Search Console does not give a "
        "site-wide indexed count through this connection.", "",
        *table(["Page", "Status", "Last crawl"],
               [[path(i["url"]), i["coverageState"], (i.get("lastCrawlTime") or "never")[:10]]
                for i in inspections]), "",
        "Search Console hides rare queries, so query rows do not add up to the totals.", "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = build(json.loads(args.data.read_text(encoding="utf-8")))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"written {args.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()
