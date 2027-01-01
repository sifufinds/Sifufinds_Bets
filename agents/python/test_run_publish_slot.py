import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import run_publish_slot as r
from run_publish_slot import Runner

# Stand-in for publish_queue.py inside the sandbox repo: publishes the first
# approved item by appending its id to blog/posts.json.
FAKE_QUEUE = '''
import json, sys
from pathlib import Path
root = Path(__file__).resolve().parents[2]
items = root / "agents" / "content_queue" / "items"
posts = root / "blog" / "posts.json"
def save(p, d): p.write_text(json.dumps(d))
if sys.argv[1] == "fail":
    p = items / (sys.argv[2] + ".json"); save(p, {"status": "failed"}); sys.exit(0)
for p in sorted(items.glob("*.json")):
    if json.loads(p.read_text())["status"] == "approved":
        save(posts, json.loads(posts.read_text()) + [p.stem])
        save(p, {"status": "published"}); sys.exit(0)
sys.exit(3)
'''
# Gate that rejects any article whose id starts with "bad".
FAKE_GATE = '''
import json, sys
sys.exit(1 if any(p.startswith("bad") for p in json.load(open("blog/posts.json"))) else 0)
'''


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   cwd=cwd, check=True, capture_output=True)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin, self.work = self.tmp / "origin.git", self.tmp / "work"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.tmp, "clone", "-q", str(self.origin), str(self.work))
        for path, text in {"agents/python/publish_queue.py": FAKE_QUEUE, "gate.py": FAKE_GATE,
                           "blog/posts.json": "[]"}.items():
            self.write(self.work, path, text)
        self.commit(self.work, "init")
        git(self.work, "config", "user.email", "t@t")
        git(self.work, "config", "user.name", "t")

    def write(self, root, path, text):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)

    def commit(self, root, message):
        git(root, "add", "-A")
        git(root, "commit", "-qm", message)
        git(root, "push", "-q", "origin", "HEAD:main")

    def queue_item(self, item_id):
        self.write(self.work, f"agents/content_queue/items/{item_id}.json", '{"status": "approved"}')
        self.commit(self.work, f"queue {item_id}")

    def published(self):
        out = subprocess.run(["git", "show", "main:blog/posts.json"], cwd=self.origin,
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_publishes_and_reports_the_commit(self):
        self.queue_item("good")
        code, sha, failed = Runner(self.work, ["gate.py"]).run(2)
        self.assertEqual((code, failed, self.published()), (0, [], ["good"]))
        self.assertTrue(sha)

    def test_article_failing_a_gate_does_not_block_the_next(self):
        self.queue_item("bad-one")
        self.queue_item("good")
        code, _, failed = Runner(self.work, ["gate.py"]).run(2)
        self.assertEqual((code, failed, self.published()), (0, ["bad-one"], ["good"]))

    def test_missing_article_reports_unfilled_slot(self):
        self.assertEqual(Runner(self.work, ["gate.py"]).run(2), (3, "", []))

    def test_broken_site_does_not_blame_the_article(self):
        self.queue_item("good")
        self.write(self.work, "broken.py", "raise SystemExit(1)")
        self.commit(self.work, "break the site")
        code, _, failed = Runner(self.work, ["broken.py"]).run(2)
        self.assertEqual((code, failed, self.published()), (1, [], []))

    def test_retries_when_another_bot_pushes_first(self):
        self.queue_item("good")
        other = self.tmp / "other"
        git(self.tmp, "clone", "-q", str(self.origin), str(other))
        test = self

        class Raced(Runner):
            raced = False

            def commit_and_push(self, message):
                if not self.raced:
                    self.raced = True
                    test.write(other, "news.txt", "breaking")
                    test.commit(other, "news bot")
                return super().commit_and_push(message)

        code, _, _ = Raced(self.work, ["gate.py"]).run(2)
        self.assertEqual((code, self.published()), (0, ["good"]))


class DueSlotTest(unittest.TestCase):
    def test_a_late_run_makes_up_every_due_slot(self):
        at = lambda hour: datetime(2027, 1, 1, hour, tzinfo=timezone.utc)
        self.assertEqual(r.due_slots(at(6)), [])
        self.assertEqual(r.due_slots(at(12)), [1, 2])
        self.assertEqual(r.due_slots(at(23)), [1, 2, 3])

    def test_empty_slot_does_not_block_later_ones_or_lose_the_sha(self):
        class Fake:
            def run(self, slot):
                return {1: (r.UNFILLED, "", []), 2: (0, "abc", []), 3: (0, "", [])}[slot]

        self.assertEqual(r.run_due(Fake(), [1, 2, 3]), (0, "abc", [], [1]))


if __name__ == "__main__":
    unittest.main()
