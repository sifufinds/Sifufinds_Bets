import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agent_sports_blog
import publish_queue as q

BODY = ("Nigeria football betting explained. [Guides](https://sifufinds.com/guides/). "
        + " ".join(f"word{i}" for i in range(600)))
DRAFT = {"id": "claude-test", "source": "claude", "title": "How accumulator odds work in Nigeria",
         "slug": "accumulator-odds-nigeria-explained", "excerpt": "x" * 100, "body": BODY,
         "sources": [{"url": "https://example.org", "checked": "2026-12-31"}]}


class PublishQueueTest(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        (root / "settings.json").write_text('{"paused": false, "auto_approve": true, "rapidwombat_republication_rights_confirmed": true}')
        self.saved = []
        for patch in (mock.patch.object(q, "QUEUE", root),
                      mock.patch.object(agent_sports_blog, "load_posts", lambda: list(self.saved)),
                      mock.patch.object(agent_sports_blog, "save_posts", self._save),
                      mock.patch.object(q, "dead_links", lambda body: []),
                      mock.patch("generate_blog_feature_image.ensure_feature_image", lambda post: "/x.png")):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = root

    def _save(self, posts):
        self.saved = posts

    def article(self, item_id, source, approve=True):
        n = sum(map(ord, item_id))
        body = ("Kenya football betting. [Guides](https://sifufinds.com/guides/). "
                + " ".join(f"{item_id}{i}{n}" for i in range(600)))
        q.add({**DRAFT, "id": item_id, "source": source, "title": " ".join(f"{item_id}{w}" for w in ("odds", "guide", "kenya")),
               "slug": f"{item_id}-guide", "body": body})
        if approve:
            q.set_status(item_id, "approved", "test")

    def status(self, item_id):
        return q.load(item_id)["status"]

    def test_each_slot_takes_its_own_source_once(self):
        for item_id, source in (("claude-a", "claude"), ("wombat-a", "rapidwombat"), ("claude-b", "claude")):
            self.article(item_id, source)
        self.assertEqual([q.publish(n, False) for n in (1, 2, 3)], [0, 0, 0])
        self.assertEqual([p["id"] for p in self.saved], ["claude-b", "claude-a", "wombat-a"])
        self.assertEqual([q.load(i)["slot"] for i in ("wombat-a", "claude-a", "claude-b")], [1, 2, 3])

    def test_slot_one_never_takes_a_claude_article(self):
        self.article("claude-a", "claude")
        self.assertEqual(q.publish(1, False), 3)
        self.assertEqual(self.saved, [])

    def test_rejected_article_is_skipped_and_listed(self):
        self.article("claude-a", "claude", approve=False)
        q.set_status("claude-a", "rejected", "off topic")
        self.assertEqual(q.publish(2, False), 3)
        self.assertEqual([(i["id"], i["status"]) for i in q.items()], [("claude-a", "rejected")])

    def test_published_article_cannot_be_changed_or_published_again(self):
        self.article("claude-a", "claude")
        q.publish(2, False)
        with self.assertRaises(SystemExit):
            q.set_status("claude-a", "approved", "again")
        q.add(q.load("claude-a"))
        self.assertEqual(self.status("claude-a"), "published")

    def test_failed_article_does_not_block_the_next_and_can_be_retried(self):
        self.article("claude-a", "claude")
        self.article("claude-b", "claude")
        with mock.patch.object(q, "dead_links", lambda body: ["https://x/404"] if "claude-a" in body else []):
            self.assertEqual(q.publish(2, False), 0)
        self.assertEqual((self.status("claude-a"), self.status("claude-b")), ("failed", "published"))
        q.set_status("claude-a", "approved", "link fixed")
        self.assertEqual(q.publish(3, False), 0)
        self.assertEqual(self.status("claude-a"), "published")

    def test_crash_while_building_one_article_marks_only_that_one_failed(self):
        self.article("claude-a", "claude")
        with mock.patch.object(q, "publish_item", side_effect=OSError("disk full")):
            self.assertEqual(q.publish(2, False), 3)
        self.assertEqual(self.status("claude-a"), "failed")

    def test_dry_run_changes_nothing(self):
        self.article("claude-a", "claude")
        self.assertEqual(q.publish(2, True), 0)
        self.assertEqual((self.saved, self.status("claude-a")), ([], "approved"))

    def test_draft_duplicating_a_queued_one_is_flagged(self):
        self.article("claude-a", "claude", approve=False)
        first = q.load("claude-a")
        problems = " | ".join(q.validate({**first, "id": "claude-z"}, q.queued_as_posts("claude-z")))
        self.assertIn("slug already used", problems)

    def test_update_replaces_the_old_article_without_adding_a_page(self):
        old = {"id": "post-1", "slug": "old-guide", "title": DRAFT["title"], "body": BODY,
               "published_at": "2026-07-01T00:00:00+00:00"}
        self.saved = [old]
        q.add({**DRAFT, "slug": "old-guide", "updates": "old-guide"})
        q.set_status("claude-test", "approved", "test")
        self.assertEqual(q.publish(2, False), 0)
        self.assertEqual(len(self.saved), 1)
        post = self.saved[0]
        self.assertEqual((post["id"], post["published_at"]), ("post-1", old["published_at"]))
        self.assertIn("updated_at", post)

    def test_update_needs_an_existing_article(self):
        problems = " | ".join(q.validate({**DRAFT, "updates": DRAFT["slug"]}, []))
        self.assertIn("nothing to update", problems)

    def test_auto_approval_requires_source_notes_and_rapidwombat_rights(self):
        item = {"status": "pending", "source": "claude", "sources": [{"url": "https://example.org"}], "review_notes": "Sources opened."}
        settings = {"auto_approve": True, "publish_unverified": False}
        self.assertTrue(q.eligible(item, settings))
        self.assertFalse(q.eligible({**item, "review_notes": "not opened; network blocked"}, settings))
        self.assertFalse(q.eligible({**item, "sources": []}, settings))
        self.assertFalse(q.eligible({**item, "status": "rejected"}, settings))
        transient = {**item, "status": "failed", "problems": ["source could not be accessed (URLError): https://example.org"]}
        self.assertTrue(q.eligible(transient, settings))
        permanent = {**item, "status": "failed", "problems": ["body under 500 words"]}
        self.assertFalse(q.eligible(permanent, settings))
        rapid = {**item, "source": "rapidwombat"}
        self.assertFalse(q.eligible(rapid, settings))
        self.assertTrue(q.eligible(rapid, {**settings, "rapidwombat_republication_rights_confirmed": True}))
        self.assertFalse(q.eligible({**rapid, "status": "approved"}, settings))
        self.assertTrue(q.eligible({**rapid, "status": "approved"}, {**settings, "rapidwombat_republication_rights_confirmed": True}))
        self.assertTrue(q.eligible({**item, "status": "approved"}, settings))
        for note in ("unable to verify", "not independently checked", "verification failed"):
            self.assertFalse(q.eligible({**item, "review_notes": note}, settings))

    def test_source_access_check_rejects_invalid_and_unreachable_sources(self):
        self.assertTrue(q.source_access_problems({"sources": [{"url": "not-a-url"}]}))
        with mock.patch("publish_queue.urllib.request.urlopen", side_effect=OSError("blocked")):
            problems = q.source_access_problems({"sources": [{"url": "https://example.org"}]})
        self.assertIn("could not be accessed", problems[0])
        for url in ("http://example.org", "https://localhost/admin", "https://127.0.0.1/"):
            self.assertTrue(q.source_access_problems({"sources": [{"url": url}]}))
        response = mock.MagicMock()
        response.status = 200
        response.geturl.return_value = "http://127.0.0.1/internal"
        response.read.return_value = b"content"
        response.__enter__.return_value = response
        with mock.patch("publish_queue.urllib.request.urlopen", return_value=response):
            problems = q.source_access_problems({"sources": [{"url": "https://example.org"}]})
        self.assertIn("redirected to an invalid URL", problems[0])

    def test_rapidwombat_testing_claims_are_caught(self):
        self.assertTrue(q.FIRST_HAND_RE.search("SifuFinds tracks withdrawal times"))
        self.assertFalse(q.FIRST_HAND_RE.search("SifuFinds lists bookmakers"))

    def test_pending_article_is_not_published(self):
        q.add(DRAFT)
        self.assertEqual(q.publish(2, False), 3)
        self.assertEqual(self.saved, [])

    def test_approved_article_publishes_once(self):
        q.add(DRAFT)
        q.set_status("claude-test", "approved", "test")
        self.assertEqual(q.publish(2, False), 0)
        self.assertEqual(q.publish(2, False), 0)
        self.assertEqual(q.publish(3, False), 3)
        self.assertEqual(len(self.saved), 1)

    def test_pause_stops_publishing(self):
        q.add(DRAFT)
        q.set_status("claude-test", "approved", "test")
        (self.root / "settings.json").write_text(json.dumps({"paused": True}))
        self.assertEqual(q.publish(2, False), 0)
        self.assertEqual(self.saved, [])

    def test_validation_rejects_duplicates_thin_and_unsourced(self):
        existing = [{"id": "a", "slug": DRAFT["slug"], "title": DRAFT["title"], "body": BODY}]
        problems = " | ".join(q.validate(DRAFT, existing))
        for expected in ("slug already used", "title competes", "body duplicates"):
            self.assertIn(expected, problems)
        weak = {**DRAFT, "body": "Nigeria betting guaranteed win", "sources": []}
        problems = " | ".join(q.validate(weak, []))
        for expected in ("body under", "banned wording", "needs sources", "no internal link"):
            self.assertIn(expected, problems)


if __name__ == "__main__":
    unittest.main()
