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
        (root / "settings.json").write_text('{"paused": false}')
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


    def test_rejected_article_never_publishes(self):
        q.add(DRAFT)
        q.set_status("claude-test", "rejected", "editorial rejection")
        self.assertEqual(q.publish(2, False), 3)
        self.assertEqual(self.saved, [])

    def test_each_slot_only_publishes_its_assigned_source(self):
        rapid = {**DRAFT, "id": "rapid-test", "source": "rapidwombat",
                 "title": "African football betting guide from RapidWombat",
                 "slug": "rapid-african-football-guide"}
        claude_two = {**DRAFT, "id": "claude-test-two",
                      "title": "How decimal odds work for Kenyan football",
                      "slug": "decimal-odds-kenya"}
        with mock.patch.object(q, "validate", return_value=[]):
            q.add(rapid)
            q.add(DRAFT)
            q.add(claude_two)
            q.set_status("rapid-test", "approved", "test")
            q.set_status("claude-test", "approved", "test")
            q.set_status("claude-test-two", "approved", "test")

        self.assertEqual(q.publish(1, False), 0)
        self.assertEqual(self.saved[0]["_source"], "rapidwombat")
        self.assertEqual(q.publish(2, False), 0)
        self.assertEqual(self.saved[0]["_source"], "claude")
        self.assertEqual(self.saved[0]["id"], "claude-test")
        self.assertEqual(q.publish(3, False), 0)
        self.assertEqual(self.saved[0]["id"], "claude-test-two")

    def test_invalid_approved_item_does_not_block_next_valid_item(self):
        second = {**DRAFT, "id": "claude-test-two",
                  "title": "How decimal odds work for Kenyan football",
                  "slug": "decimal-odds-kenya"}
        with mock.patch.object(q, "validate", return_value=[]):
            q.add(DRAFT)
            q.add(second)
            q.set_status("claude-test", "approved", "test")
            q.set_status("claude-test-two", "approved", "test")

        with mock.patch.object(q, "validate", side_effect=[["factual check failed"], []]), \
             mock.patch.object(q, "dead_links", return_value=[]):
            self.assertEqual(q.publish(2, False), 0)

        statuses = {item["id"]: item["status"] for item in q.items()}
        self.assertEqual(statuses["claude-test"], "failed")
        self.assertEqual(statuses["claude-test-two"], "published")
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.saved[0]["id"], "claude-test-two")


if __name__ == "__main__":
    unittest.main()
