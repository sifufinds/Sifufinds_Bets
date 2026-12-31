# Weekly SEO report

Ask Claude in this repository: "Run the weekly SEO report as described in docs/WEEKLY-REPORT.md".

1. Use the last complete 7 days (ending 3 days ago) and the 7 before, from the OpenSEO connector, project `d4db6d11-fcbe-4d8f-a346-d4f6219c9e37`: by date (both weeks), by page (both weeks), by query (this week), and `inspect_urls` for the priority pages in `docs/seo-reports/*.json` (10 at most).
2. Save them as `docs/seo-reports/<end-date>.json` with the keys named in `scripts/weekly_seo_report.py`.
3. `python3 scripts/weekly_seo_report.py docs/seo-reports/<end-date>.json --out docs/seo-reports/<end-date>.md`

A scheduled Monday task, "SifuFinds weekly SEO check (OpenSEO)", already reports issues and 28-day totals in chat; this report adds week-on-week and article-level tables kept in the repository. No index count for the whole site is available through this connection.
