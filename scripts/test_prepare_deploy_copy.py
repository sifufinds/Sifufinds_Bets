import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from prepare_deploy_copy import stamp_month, sync_hreflang

EN = '<head>\n<link rel="alternate" hreflang="en" href="x">\n<link rel="alternate" hreflang="x-default" href="x">\n</head>'


class PrepareDeployCopyTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for name in ("post", "post-fr"):
            (self.root / "blog" / name).mkdir(parents=True)
            (self.root / "blog" / name / "index.html").write_text(EN)

    def test_english_page_links_back_to_translation_and_is_idempotent(self):
        self.assertEqual(sync_hreflang(self.root), 2)
        html = (self.root / "blog/post/index.html").read_text()
        self.assertIn('hreflang="fr" href="https://sifufinds.com/blog/post-fr/"', html)
        self.assertEqual(html.count('hreflang="x-default"'), 1)
        self.assertEqual(sync_hreflang(self.root), 0)

    def test_noindex_translation_is_not_referenced(self):
        (self.root / "blog/post-fr/index.html").write_text('<meta name="robots" content="noindex">')
        self.assertEqual(sync_hreflang(self.root), 0)

    def test_homepage_month(self):
        (self.root / "index.html").write_text('<span id="hero-mon">August 2026</span>')
        stamp_month(self.root, datetime(2027, 1, 1))
        self.assertIn(">January 2027<", (self.root / "index.html").read_text())


if __name__ == "__main__":
    unittest.main()
