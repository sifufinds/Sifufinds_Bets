"""Tests for the competitor spy agent (no network, no LLM).

Run: python3 test_competitor_spy.py
"""
import unittest

import agent_competitor_spy as spy
from utils import competitor_refresh as refresh


class SpyTests(unittest.TestCase):
    def test_budget_never_exceeds_cap(self):
        budget = spy.Budget(limit=3)
        self.assertTrue(budget.take(2))
        self.assertFalse(budget.take(2))
        self.assertEqual(budget.used, 2)

    def test_operator_and_ignored_domains(self):
        self.assertTrue(spy.is_operator("kwikbet.co.ke"))
        self.assertTrue(spy.is_operator("ke.1xbet.com"))
        self.assertFalse(spy.is_operator("mybettingsites.com"))
        self.assertTrue(spy.is_ignored("m.youtube.com"))

    def test_our_position(self):
        results = [{"url": "https://a.com/x"}, {"url": "https://www.sifufinds.com/y/"}]
        self.assertEqual(spy.our_position(results), 2)
        self.assertIsNone(spy.our_position(results[:1]))

    def test_gaps_need_two_rivals_and_skip_what_we_cover(self):
        rivals = [
            {"headings": ["Payment methods", "Tax on winnings"]},
            {"headings": ["How to deposit with M-Pesa", "Betting tax in Kenya", "Jackpots"]},
        ]
        ours = {"headings": ["M-Pesa payments"]}
        self.assertEqual(spy.topic_gaps(rivals, ours), ["Tax on winnings"])

    def test_page_metrics(self):
        md = "## Best apps\n\n| a | b |\n|---|---|\n\n### Is it legal?\n\nYes it is."
        metrics = spy.page_metrics(md)
        self.assertEqual(metrics["headings"], ["Best apps", "Is it legal?"])
        self.assertEqual((metrics["tables"], metrics["questions"]), (1, 1))


class RefreshTests(unittest.TestCase):
    FACTS = "Bonus: 200% up to KSh 5,000. Regulator: BCLB"

    def _text(self, extra: str) -> str:
        return "## Payment methods\n\n" + "plain words here " * 60 + extra

    def test_accepts_grounded_text(self):
        self.assertEqual(refresh.validate_addition(self._text("Up to KSh 5,000."), self.FACTS), [])

    def test_rejects_invented_numbers_and_claims(self):
        self.assertTrue(refresh.validate_addition(self._text("Paid in 7 minutes."), self.FACTS))
        self.assertTrue(refresh.validate_addition(self._text("A guaranteed win."), self.FACTS))
        self.assertTrue(refresh.validate_addition(self._text("[x](/y)"), self.FACTS))

    def test_list_numbering_is_not_an_invented_number(self):
        steps = "\n1. one\n2. two\n3. three"
        self.assertEqual(refresh.validate_addition(self._text(steps), self.FACTS), [])

    def test_ignores_match_previews(self):
        posts = [{"title": "Kenya betting: sites to watch for the best tie", "slug": "preview"}]
        finding = {"keyword": "best betting sites Kenya 2026", "country": "Kenya"}
        self.assertIsNone(refresh.find_guide(finding, posts))

    def test_inserts_before_faq(self):
        body = "## Intro\n\ntext\n\n## FAQ\n\n### Q?\n\nA."
        out = refresh.insert_before_faq(body, "## New\n\nmore")
        self.assertLess(out.index("## New"), out.index("## FAQ"))

    def test_finds_guide_for_keyword(self):
        posts = [{"title": "Best Betting Sites in Kenya 2026", "slug": "best-betting-sites-kenya"}]
        finding = {"keyword": "best betting sites Kenya 2026", "country": "Kenya"}
        self.assertIs(refresh.find_guide(finding, posts), posts[0])
        self.assertIsNone(refresh.find_guide({**finding, "country": "Ghana"}, posts))


if __name__ == "__main__":
    unittest.main()
