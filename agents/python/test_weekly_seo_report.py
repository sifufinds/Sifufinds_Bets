import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "weekly", Path(__file__).resolve().parents[2] / "scripts" / "weekly_seo_report.py")
weekly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(weekly)


def row(key, clicks, impressions, position):
    return {"keys": [key], "clicks": clicks, "impressions": impressions, "position": position}


class WeeklyReportTest(unittest.TestCase):
    def test_totals_weight_position_by_impressions(self):
        got = weekly.totals([row("a", 1, 3, 2), row("b", 0, 1, 10), row("c", 0, 0, 0)])
        self.assertEqual((got["clicks"], got["impressions"], got["ctr"], got["position"]), (1, 4, 0.25, 4.0))

    def test_empty_week_does_not_divide_by_zero(self):
        self.assertEqual(weekly.totals([])["ctr"], 0.0)

    def test_report_separates_articles_and_counts_indexed_pages(self):
        site = "https://sifufinds.com"
        report = weekly.build({
            "start": "s", "end": "e", "current_daily": [], "previous_daily": [],
            "pages": [row(site + "/blog/post/", 1, 2, 3), row(site + "/odds/", 0, 1, 1)],
            "inspections": [
                {"url": site + "/", "coverageState": "Submitted and indexed"},
                {"url": site + "/a/", "coverageState": "Crawled - currently not indexed"}]})
        articles = report.split("## Articles")[1].split("## All pages")[0]
        self.assertIn("/blog/post/", articles)
        self.assertNotIn("/odds/", articles)
        self.assertIn("1 of 2 checked pages are indexed", report)


if __name__ == "__main__":
    unittest.main()
