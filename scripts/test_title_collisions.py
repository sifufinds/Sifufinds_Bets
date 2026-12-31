#!/usr/bin/env python3
"""Incremental page generation must never create a duplicate <title>.

Run: python3 scripts/test_title_collisions.py
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gen_blog_post_pages as gen  # noqa: E402

PLAIN = "Kano Pillars vs Rivers United Betting Tips | SifuFinds"
TITLE = "Kano Pillars vs Rivers United Betting Tips"


def post(slug, published_at):
    return {"slug": slug, "title": TITLE, "published_at": published_at}


class IncrementalTitleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(setattr, gen, "BASE", gen.BASE)
        gen.BASE = self.tmp.name

    def write_page(self, slug, title):
        folder = os.path.join(self.tmp.name, "blog", slug)
        os.makedirs(folder)
        with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
            f.write(f"<title>{title}</title>")

    def test_new_post_does_not_take_an_existing_pages_title(self):
        self.write_page("kano-uganda", PLAIN)
        posts = [post("kano-zambia", "2026-12-30"), post("kano-uganda", "2026-12-29")]

        stale = gen.resolve_title_collisions(posts, keep_existing=True)

        self.assertEqual(stale, set())
        self.assertNotEqual(gen._TITLE_TAG_OVERRIDES.get("kano-zambia", PLAIN), PLAIN)

    def test_clash_already_on_disk_rewrites_only_the_newer_page(self):
        self.write_page("kano-uganda", PLAIN)
        self.write_page("kano-zambia", PLAIN)
        posts = [post("kano-zambia", "2026-12-30"), post("kano-uganda", "2026-12-29")]

        stale = gen.resolve_title_collisions(posts, keep_existing=True)

        self.assertEqual(stale, {"kano-zambia"})
        self.assertNotEqual(gen._TITLE_TAG_OVERRIDES["kano-zambia"], PLAIN)

    def test_full_rebuild_keeps_every_title_unique(self):
        posts = [post("kano-zambia", "2026-12-30"), post("kano-uganda", "2026-12-29")]

        gen.resolve_title_collisions(posts)

        titles = {gen._TITLE_TAG_OVERRIDES.get(p["slug"], PLAIN) for p in posts}
        self.assertEqual(len(titles), 2)


class UnclosedLinkTests(unittest.TestCase):
    def test_unclosed_nested_link_becomes_plain_text(self):
        posts = [{"slug": "x", "body": "Read our [reviews]([https://www.sifufinds](https://www.sifufinds)**Updated**"}]

        gen.sanitize_internal_links(posts)

        self.assertEqual(posts[0]["body"], "Read our reviews**Updated**")


if __name__ == "__main__":
    unittest.main()
