# SifuFinds Phase 2 assessment

**Prepared:** 31 December 2026  
**Repository:** `sifufinds/Sifufinds_Bets`  
**Base:** `main` after PR #90  
**Safety:** This branch contains no live article publication, no merge, no deployment, and no Hostinger hPanel changes.

## Executive status

This is a partial, evidence-based assessment, not a sign-off that the three-slot publishing operation is production-ready.

| Workstream | Result | Evidence / blocker |
|---|---|---|
| Existing licensing draft | Do not publish as a new URL | An existing evergreen licensing URL already targets the same intent and contains outdated regulator references. |
| Existing probability draft | Calculations check out; editorial expansion still required | 2.10 / 3.30 / 3.60 example gives 105.7% book sum and 5.7% overround. |
| Queue tests | Additional regression tests added on this branch | Not executed in this environment; no safe workflow dispatch or local repository checkout available. |
| End-to-end queue slots | Not verified | No evidence of a complete three-slot test with isolated fixtures and no live publication. |
| Claude daily generation | Not implemented | A Claude Code subscription/session is not a supported unattended GitHub Actions model endpoint. No paid API or key fallback added. |
| RapidWombat rights | Unconfirmed | Account-specific subscription settings are not accessible from this repository connection. |
| Geo access | Not verified | No country-specific HTTP probe was run in this phase. |
| Website quality audit | Blocked by crawler access / audit credits | OpenSEO audit was refused at the root; rendered 50-page retry required credits not available. |
| Search Console reporting | Data connection verified | Connected property: `https://sifufinds.com/`; data available through 28 Dec 2026. |
| Weekly report automation | Not implemented | Requires a supported GSC export/API credential path in Actions. |

## 1. Licensing article: recommendation

Do not publish `claude-2026-12-31-check-licence` as a competing general Africa licensing article.

The existing canonical candidate is:

- `/blog/how-to-choose-safe-licensed-betting-site-africa/`
- Current title: **How to Choose a Safe, Licensed Betting Site in Africa**

It already covers the same broad query intent and includes a four-country regulator table. Its Kenya and Nigeria details are now outdated. Update this existing article and its country table, then remove/close the duplicate queue draft after editorial sign-off. Preserve the existing URL.

### Verified primary sources

- Kenya: the Gambling Control Act, 2025 establishes the Gambling Regulatory Authority of Kenya. The GRA's transition notice stated the transition was expected to finish by the end of February 2026. The current official GRA licensed-operators page is labelled **2025/26** and lists operators, trading names, licence numbers/status and domains. Check the register again before publication and do not describe this as a 2026/27 register unless the regulator publishes one.
  - https://gra.go.ke/transition-from-the-betting-control-and-licensing-board-to-the-gambling-regulatory-authority-of-kenya/
  - https://gra.go.ke/licensed-operators/
  - https://gra.go.ke/wp-content/uploads/2026/03/Gambling-Control-Act.pdf
- Nigeria: the Supreme Court decision of 22 November 2024 in Suit SC/1/2008 is cited by the Lagos State Lotteries and Gaming Authority as affirming state legislative competence over lotteries/gaming within states. Avoid claiming there is a single national licence that authorises operators in every state. Explain that users should verify the operator's authorisation for the state where they are located and consult the relevant state regulator. Do not extrapolate the Lagos regulator's position to every state without checking each jurisdiction.
  - https://lslga.org/supreme-court-nullifies-national-lottery-act-national-lottery-regulatory-commission-nlrc-in-landmark-judgement/
- Ghana: the Gaming Commission's official licensed-operators page is the correct register. At the time checked, the visible entries carried issue dates of 1 January 2026 and expiry dates of 31 December 2026. As this report is dated 31 December 2026, re-check the list after renewal before asserting current 2027 licensing.
  - https://www.gamingcommission.gov.gh/licensed-operators/
  - https://www.gamingcommission.gov.gh/faqs/
- South Africa: bookmakers are licensed provincially. The NGB says legal online betting is through bookmakers licensed in South Africa for online betting; its verified operators page says it is sourced from Provincial Licensing Authorities and was last updated 7 December 2026.
  - https://www.ngb.org.za/verified-operators/
  - https://www.ngb.org.za/faqs/
  - https://www.ngb.org.za/enforcement/

### Editorial corrections required in existing article

- Replace the BCLB-only Kenya wording with GRA, and link directly to the current GRA register.
- Do not imply that the 2025/26 register is necessarily valid for 2026/27. Add a last-checked date and a warning to confirm status with GRA.
- Replace the NLRC-only Nigeria wording with state-by-state verification. Explain that the 2024 Supreme Court decision makes blanket nationwide licence claims unsafe.
- Replace generic Ghana claims with the Gaming Commission register and a last-checked date. The visible 2026 licences expire on 31 December 2026.
- Link South Africa to the NGB verified operators portal and explain provincial licensing.
- Remove unsupported claims that a licence automatically guarantees withdrawals, segregated player funds, specific payment integrations or guaranteed dispute outcomes.
- Avoid ranking or naming operators as licensed unless the matching legal entity, trading name, activity, domain and territory can be verified in the regulator's current register.

## 2. Probability draft: calculation review

For decimal odds 2.10, 3.30 and 3.60:

- Implied probabilities: 1/2.10 = 47.619%; 1/3.30 = 30.303%; 1/3.60 = 27.778%.
- Sum: 105.700%.
- Overround: 105.700% - 100% = 5.700 percentage points.

The calculations are correct. Expand the example by explaining that the sum above 100% is the bookmaker's overround, not a guaranteed profit on each individual bet. Show how proportional normalisation gives approximate no-margin shares: 47.619/105.700 = 45.05%, 30.303/105.700 = 28.67%, and 27.778/105.700 = 26.28%. Clarify that this is a simplified way to remove the margin, not proof of the true probabilities.

Improve African usefulness with currency-neutral examples and a short section on comparing the same market across local operators, checking whether odds are pre-match/live, and noting that prices vary by country and account. Include a responsible-gambling note. Do not repeat the target phrase unnaturally.

## 3. Publishing queue

The existing unit tests cover pending items, a single approved Claude slot, duplicate prevention, pause and basic validation. This branch adds regression tests for rejected items, the expected source per slot, and continuing to a later valid article after a preceding approved article fails validation.

These tests have **not been executed** in this environment. Therefore they are not evidence that the queue passes.

A production-grade test still needs isolated fixtures and a full CI run covering:
- queue listing and status transitions;
- approval and rejection;
- RapidWombat only in slot 1, Claude only in slots 2 and 3;
- one item cannot be selected twice, including when two slot runs overlap;
- already-published item cannot publish again;
- missing source item is a clean no-op;
- invalid article is marked failed and does not block later valid content;
- retry is idempotent and does not double-publish;
- paused setting prevents all publication;
- successful real publication triggers and verifies a live deployment stamp.

The queue workflow is not currently covered by the repository's generic retry/watchdog workflow list. Add a queue-specific bounded retry only after testing idempotency and concurrency. A generic blind re-run is not sufficient.

## 4. Claude draft generation

No unattended Claude Code subscription invocation has been established. GitHub Actions cannot use an interactive Claude Code subscription simply by scheduling a workflow. Implementing this by adding a Claude API key, another paid LLM API or an unapproved key-based fallback would violate the existing project rules.

A compliant design needs a supported, authorised execution environment that can run Claude Code on a schedule (or a human-triggered Claude Code session), read the existing content inventory and connected Search Console exports, and write only pending queue JSON files. The current approval queue remains the publication boundary. Until that execution environment is explicitly available and authorised, the two-draft daily target is **not automated**.

## 5. RapidWombat rights

The repository API key and article feed do not expose the user's subscription contract or account settings. Ownership of submitted/user-created content is not enough by itself to prove a licence to commercially republish generated material or to redistribute it on a separate affiliate website.

Keep the import and human approval gate. Do not infer permission from the existence of an API or export endpoint. Obtain a written response from RapidWombat support to the questions in `docs/RAPIDWOMBAT_RIGHTS_QUERY.md`.

## 6. Geo access

No UK, Kenya, South Africa, Nigeria or US HTTP status-code measurements were collected in this phase. Do not infer country access from the IP of this session or from a single deployment verification probe. Test the homepage, a country landing page and a blog URL from each location, record status, final URL, redirect chain and crawler behaviour. Keep the existing Hostinger country policy unchanged until the results are reviewed.

## 7. Site quality and Search Console

OpenSEO project **Sifufinds.com** is connected to `https://sifufinds.com/`.

Search Console data retrieved:
- 28-day window: 1–28 December 2026 (latest data returned).
- 17 page rows with recorded performance.
- The homepage returned 2 clicks / 15 impressions (average position 22.6).
- `/odds/` returned 2 clicks / 3 impressions (position 4).
- `/best-betting-in-kenya/` returned 1 click / 2 impressions (position 4).
- `/blog/` returned 1 click / 3 impressions (position 6.3).
- Uganda query cluster appeared at positions around 76–82, indicating a content/visibility opportunity rather than an established ranking.

For 28 September–28 December 2026, Search Console returned 109 page rows. Top rows included the homepage (7 clicks / 49 impressions), `/blog/` (4 / 25), `/bonuses/reload-bonus/` (4 / 6), `/bookmakers/` (4 / 15), and `/tips/` (4 / 25).

The first domain crawl was refused after one attempted page. A rendered 50-page Lighthouse audit was then refused because the available OpenSEO credit balance could not cover the quoted $0.07. Consequently no verified Lighthouse scores, Core Web Vitals, mobile accessibility scores, or full broken-link/sitemap crawl results are reported here.

## 8. Weekly SEO reporting process

Recommended repeatable weekly process:
1. Every Monday, retrieve the previous complete 7-day Search Console period and the preceding 7-day comparison period.
2. Export page and query dimensions, plus country and device splits.
3. Report clicks, impressions, CTR and average position; include week-on-week absolute and percentage changes.
4. Report top 20 pages, top 20 queries, pages gaining/losing clicks, and high-impression queries ranking positions 5–20.
5. Report article-level metrics by canonical URL and flag cannibalisation where one query maps to multiple pages.
6. Include indexing counts from URL Inspection / Page Indexing exports. Search Console performance data alone does not provide the indexed-page count.
7. Store a dated CSV and Markdown summary in the reporting archive. Do not commit account credentials or tokens.

The report automation is not yet installed. The connected OpenSEO data was read successfully in this assessment, but no authenticated GitHub Actions connection to that data source was verified.

## 9. Deployment and approval

No articles were approved, rejected, published or deployed in this phase. No changes were made to `main` or Hostinger. The branch is intended for review only. Do not merge it until the test suite has been executed and the remaining implementation work has been completed and independently checked.
