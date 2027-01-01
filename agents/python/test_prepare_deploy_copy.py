import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "prepare", Path(__file__).resolve().parents[2] / "scripts" / "prepare_deploy_copy.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class DeployCopyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "blog").mkdir()
        (self.root / "assets").mkdir()
        (self.root / "assets" / "shared.js").write_text("js", encoding="utf-8")
        (self.root / "assets" / "shared.css").write_text("css", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_blog_index_has_summaries_and_no_bodies(self):
        posts = {"posts": [{"id": "1", "slug": "a", "title": "A", "body": "long text"}]}
        (self.root / "blog" / "posts.json").write_text(json.dumps(posts), encoding="utf-8")
        self.assertEqual(prepare.slim_blog_index(self.root), 1)
        text = (self.root / "blog" / "posts-data.js").read_text(encoding="utf-8")
        self.assertNotIn("long text", text)
        self.assertEqual(json.loads(text[len("window.POSTS_DATA="):-2])["posts"][0]["slug"], "a")

    def test_asset_versions_follow_file_content(self):
        page = self.root / "index.html"
        page.write_text('<script src="assets/shared.js?v=52"></script><link href="assets/shared.css?v=18">',
                        encoding="utf-8")
        self.assertEqual(prepare.version_assets(self.root), 1)
        first = page.read_text(encoding="utf-8")
        self.assertNotIn("v=52", first)
        self.assertEqual(prepare.version_assets(self.root), 0)
        (self.root / "assets" / "shared.js").write_text("changed", encoding="utf-8")
        self.assertEqual(prepare.version_assets(self.root), 1)
        self.assertNotEqual(page.read_text(encoding="utf-8"), first)


if __name__ == "__main__":
    unittest.main()
