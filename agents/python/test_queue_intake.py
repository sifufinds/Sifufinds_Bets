import unittest

import queue_intake

GOOD = {"id": "claude-2027-01-01-odds", "title": "t", "slug": "s", "excerpt": "e", "body": "b"}


class IntakeCleanTest(unittest.TestCase):
    def test_a_branch_cannot_approve_or_disguise_a_draft(self):
        draft = queue_intake.clean({**GOOD, "status": "approved", "source": "rapidwombat",
                                    "history": [1], "cover_image": "x"})
        self.assertEqual(draft["source"], "claude")
        for key in ("status", "history", "cover_image"):
            self.assertNotIn(key, draft)

    def test_bad_ids_and_missing_fields_are_ignored(self):
        for bad in ({**GOOD, "id": "../../posts"}, {**GOOD, "id": "rapidwombat-1"},
                    {**GOOD, "body": ""}, ["not", "a", "dict"]):
            self.assertIsNone(queue_intake.clean(bad))


if __name__ == "__main__":
    unittest.main()
