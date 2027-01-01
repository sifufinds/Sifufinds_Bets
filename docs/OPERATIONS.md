# SifuFinds operations

Last updated 2026-12-31. Where this file and an older document disagree, this file wins.

## Architecture
Static HTML built by Python generators. `blog/posts.json` is the content source. Hostinger (LiteSpeed + CDN) serves the site. GitHub Actions runs the bots and deploys.

## Deployment
1. Change code on a branch and open a pull request. `validate.yml` runs tests, every deploy gate and a trial build of the deploy copy.
2. Merging to `main` triggers `deploy_hostinger.yml`: gates, deploy-copy edits (licence wording, hidden brands, translation links, homepage month), zip, upload.
3. The run succeeds only when the live `/deploy-stamp.txt` shows this build (`scripts/verify_live.py`). The CDN blocks US runners, so it falls back to free Globalping probes in GB, ZA and NG.
4. Scheduled runs skip the upload when the live site already serves the latest commit.

## Country access (managed in hPanel, not in this repo)
Path: hPanel > Websites > sifufinds.com > CDN > Traffic blocking.
The repo cannot change this. Target policy: allow all 54 African countries and the United Kingdom, and never block verified search crawlers.
Check after any change: `https://globalping.io`, HTTP test of `sifufinds.com/deploy-stamp.txt` from the country in question; 200 is allowed, 403 is blocked. Test several networks per country, because IP-to-country data is sometimes wrong.
The site has country pages for fewer than 54 countries. Access and content coverage are separate things.

## Homepage routing
A visitor detected in a supported country goes to that country's page. Everyone else, including UK visitors and crawlers, sees the generic homepage. `?intl=1` forces it.

## Publishing
| Slot | Source | Time (UTC) |
|---|---|---|
| 1 | RapidWombat | 07:10 |
| 2 | Claude | 12:10 |
| 3 | Claude | 17:10 |

Breaking news and transfer news are not counted in these slots. They were paused on 31 December 2026 and re-enabled the same day at the owner's request, with RapidWombat pull and import (queue only). Priority writer, translation and backfill remain disabled.
The two-hourly evergreen writer (`agent_priority_content.yml`) is manual-only.

### Approve, reject, publish
Actions tab > "Publishing Queue" > Run workflow. Choose `list`, `approve` (paste the item id), `reject` or `publish`. Or locally: `python3 agents/python/publish_queue.py list`.
Drafts are JSON files in `agents/content_queue/items/`. The repo is public, so drafts are visible there before publication. Each file keeps its own history.

Automatic checks run before every publication: length, title and description length, slug, near-duplicate title or body, relevance, banned wording, internal link and dated sources (Claude), reachable cited sources, and dead external links. These checks reduce risk but do not prove factual accuracy or independently validate every claim. Do not write first-hand testing claims unless SifuFinds has recorded that testing.

**Automatic publishing is enabled.** Pending Claude drafts can publish without manual approval when `auto_approve` is true, their review notes do not disclose unverified or blocked research, every cited source URL can be fetched successfully at publish time, and all content, duplicate and compliance checks pass. A source date in JSON is not proof of access: the publisher fetches each cited URL itself. If a source is blocked or temporarily unavailable, the item is marked failed and retried automatically on later hourly runs; permanent content or compliance failures remain held. `publish_unverified` must remain false.

RapidWombat slot 1 is held unless `rapidwombat_republication_rights_confirmed` is true. The owner has confirmed that the subscription terms permit commercial republication; keep this flag true only while that permission remains valid. The rights gate applies even to manually approved items. API access alone does not establish republication rights. The publisher also rejects unsupported first-hand claims that SifuFinds tested or verified a service. Set `paused` to true to stop all slots; set `auto_approve` to false to require manual approvals.

Schedule (2027-01-01): the queue runs hourly from 07:17 to 23:17 UTC and fills every slot that is due and empty, so a late GitHub run catches up.

### RapidWombat
The daily pull (06:30 UTC) and the webhook only add articles to the queue. Needs secret `RAPIDWOMBAT_API_KEY`. Confirm your plan's terms allow republication.
Manual import: save `{"id":..,"title":..,"content":..}` and run `python3 agents/python/agent_rapidwombat_import.py --payload-file file.json --queue`.

### Claude drafts
No paid LLM API is used by this repo. Drafts come from the daily scheduled task described in `docs/DRAFTING.md`, or a Claude Code session, following these rules:
pick from Search Console queries and gaps in existing pages; check `posts.json` for the same intent; verify time-sensitive facts at the source and record url and date in `sources`; follow `CONTENT-RULEBOOK.md` and the voice rules in `CLAUDE.md`; add with `publish_queue.py add draft.json`. Do not mark a draft approved merely to bypass automated checks. Automatic publishing is the normal path for eligible drafts.
Draft fields: id, source, title, slug, excerpt, body (markdown), author, category, tags, sources, search_intent, review_notes.
Set `updates` to an existing post's slug to rewrite that post in place instead of creating a competing page.

### How a slot runs
Each slot takes new drafts from `claude/drafts-*` branches, publishes one approved article, runs the validators and pushes. A second run 90 minutes later retries. An article that fails the validators is marked failed and the next one is tried; if the site fails them without the article, nothing is published. A separate job then waits for the live site to show the commit, re-dispatching the deploy if needed. An empty slot or failed article opens one issue.
Pull requests rehearse all three slots on test articles (`scripts/rehearse_publishing.py`); nothing is published.

### Pause and resume
Set `"paused": true` in `agents/content_queue/settings.json`; set it back to resume.

## Weekly review
Report: `docs/WEEKLY-REPORT.md`.
Run `scripts/content_inventory.py` after updating `docs/gsc_pages.csv` from Search Console. Compare clicks, impressions, position, CTR, and URL Inspection status of the priority pages and each new article. Do not call a page indexed unless URL Inspection says so.

## Troubleshooting
| Symptom | Check |
|---|---|
| Deploy fails at a validate step | The log names the check and URL |
| "Hostinger reported success but the live site does not serve this build" | hPanel CDN status, then rerun |
| Deploy returns 429 | Hostinger rate limit; the cooldown job retries later |
| Issue "Publishing queue needs attention" | Open the run: empty slot or failed article |
