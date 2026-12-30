"""Run: python3 agents/python/test_affiliate_rotation.py"""
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import agent_affiliate_rotation as rot
from utils.tweet_text import tweet_len, TWEET_MAX

DAY = date(2026, 12, 30)
HIDDEN = ("tictacbet", "betxchange", "bettabet", "playbet", "betika", "pepeta", "bet9ja", "betking")


class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.brands = rot.load_brands()
        cls.plan = rot.build_plan(DAY, cls.brands)

    def test_every_brand_gets_three_offers_and_one_fact(self):
        counts = Counter((s["brand"], s["kind"]) for s in self.plan)
        for brand in self.brands:
            self.assertEqual((counts[brand, "offer"], counts[brand, "fact"]), (3, 1), brand)

    def test_all_known_brands_found_and_hidden_excluded(self):
        expected = {name for _, name in rot.TRACKING_LINKS if name}
        self.assertEqual(set(self.brands), expected)
        text = " ".join(rot.message(s, "facebook") for s in self.plan).lower()
        for hidden in HIDDEN:
            self.assertNotIn(hidden, text)

    def test_x_is_capped_and_spread_over_the_day(self):
        chosen = [s["id"] for s in self.plan if s.get("x")]
        self.assertEqual(len(chosen), rot.X_DAILY_LIMIT)
        self.assertGreaterEqual(min(b - a for a, b in zip(chosen, chosen[1:])), len(self.plan) // 6)

    def test_no_identical_posts_and_no_licence_claims(self):
        posts = [rot.message(s, "facebook") for s in self.plan]
        self.assertEqual(len(posts), len(set(posts)))
        self.assertNotIn("licensed", " ".join(posts).lower())

    def test_tweets_fit_and_every_post_is_age_gated(self):
        for slot in self.plan:
            self.assertLessEqual(tweet_len(rot.message(slot, "x")), TWEET_MAX)
            for platform in rot.PLATFORMS:
                self.assertIn("18+", rot.message(slot, platform))
                self.assertIn(rot.masked_url(slot["brand"]), rot.message(slot, platform))


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.plan = rot.build_plan(DAY)
        self.now = self.plan[-1]["due"]
        rot.STATE_FILE = Path(tempfile.mkdtemp()) / "state.json"

    def test_first_ever_run_does_not_flood_backlog(self):
        state = rot.load_state(self.now, self.plan)
        self.assertGreaterEqual(rot.next_due(self.plan, state, self.now)["due"],
                                self.now - timedelta(minutes=20))

    def test_failed_platform_retries_later_then_breaker_pauses_it(self):
        state = {"date": DAY.isoformat(), "slots": {}, "breakers": {}}
        senders = {"telegram": lambda s: True, "x": lambda s: False}
        for slot in self.plan[:3]:
            slot["x"] = True
        rot.post_slot(self.plan[0], state, senders, self.now)
        self.assertIs(rot.next_due(self.plan, state, self.now), self.plan[1])
        later = self.now + timedelta(seconds=rot.RETRY_AFTER_SECONDS + 1)
        self.assertIs(rot.next_due(self.plan, state, later), self.plan[0])
        for slot in self.plan[1:3]:
            rot.post_slot(slot, state, senders, self.now)
        self.assertTrue(rot.breaker_open(state, "x", self.now))
        self.assertTrue(state["slots"]["2"]["done"])


if __name__ == "__main__":
    unittest.main()
