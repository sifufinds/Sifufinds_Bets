# Daily Claude drafts

Cloud scheduled task **SifuFinds daily drafts (2 Claude articles for approval)**, 04:00 Europe/London every day: <https://claude.ai/code/routines/trig_01GAZgJ332eaTNLo19yVKPBq>

It uses the Claude subscription, not an API key. The task's prompt holds the drafting rules; edit it there.

1. It picks two topics from Search Console and the existing content, and writes two drafts.
2. It pushes only `agents/content_queue/items/claude-*.json` to `claude/drafts-YYYY-MM-DD`. It never touches `main`.
3. At 05:20 UTC, and before each publishing run, `agents/python/queue_intake.py` copies new drafts into the queue as `pending`. This works only once the intake code is on `main`.
4. Auto-approval publishes drafts that pass the checks (see OPERATIONS.md). Drafts marked as unverified wait for you in the **Publishing Queue** workflow.

The task stops if that day's branch already exists, and may deliver one draft or none rather than lower quality. To pause it, turn it off on the page above.
