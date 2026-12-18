"""nse-news, offline, on real feeds from Fri 2026-12-18 (tests/fixtures/nse/news).

Fixtures: Google News India RSS for INFY, M&M and KOTAKBANK; NSE's
announcements RSS (trimmed to 27 of 1,255 items); NSE's board meetings RSS;
Yahoo charts; and a SYMBOL,NAME list in EQUITY_L.csv shape for the names
(the other columns are placeholders).
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from _load import ROOT, load

FIX = os.path.join(ROOT, "tests", "fixtures", "nse", "news")
NEWS = os.path.join(ROOT, "nse-news", "news.py")
ALL = ["INFY", "M&M", "KOTAKBANK", "UTIAMC", "IKS", "FEDERALBNK", "LTF"]
NOW = "2026-12-18 21:50"


class Offline(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nse-news-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_news(self, *args):
        env = dict(os.environ, PYTHONIOENCODING="cp1252")   # an old Windows console
        p = subprocess.run([sys.executable, "-I", NEWS, "--offline", FIX] + list(args), cwd=self.dir,
                           capture_output=True, text=True, encoding="cp1252", errors="replace",
                           env=env, timeout=120)
        return p.returncode, p.stdout + p.stderr

    def items(self, *args):
        code, out = self.run_news("--json", *args)
        return code, json.loads(out)

    def test_filings_matched_by_company_name(self):
        code, doc = self.items("--symbols", *ALL, "--now", NOW, "--dry-run")
        self.assertEqual(code, 0)
        filings = {}
        for it in doc["items"]:
            if it["kind"] == "filing":
                filings.setdefault(it["symbol"], []).append(it["subject"])
        self.assertEqual(sorted(filings), ["FEDERALBNK", "IKS", "LTF", "M&M", "UTIAMC"])
        self.assertIn("Press Release", filings["M&M"])
        results = [it for it in doc["items"] if it["symbol"] == "UTIAMC" and it["important"]]
        self.assertEqual(len(results), 1)
        self.assertIn("Financial results", results[0]["summary"])

    def test_headlines_must_name_the_company(self):
        code, doc = self.items("--symbols", "INFY", "M&M", "KOTAKBANK", "--now", NOW, "--dry-run", "--no-nse")
        news = load("nse-news", "news")
        names = {"INFY": "Infosys Limited", "M&M": "Mahindra & Mahindra Limited",
                 "KOTAKBANK": "Kotak Mahindra Bank Limited"}
        heads = [it for it in doc["items"] if it["kind"] == "headline"]
        self.assertGreater(len(heads), 30)
        for it in heads:
            self.assertTrue(news.relevant(it["title"], it["symbol"], names[it["symbol"]]), it["title"])
        titles = " ".join(it["title"] for it in heads)
        self.assertNotIn("earthquake", titles.lower())
        # Kotak Mahindra Bank stories are not tagged M&M
        for it in heads:
            if it["symbol"] == "KOTAKBANK" and "Mahindra & Mahindra" not in it["title"]:
                self.assertNotIn("M&M", it["touches"], it["title"])

    def test_each_item_shows_once(self):
        code, out = self.run_news("--symbols", "INFY", "--now", NOW)
        self.assertEqual(code, 0, out)
        code, out = self.run_news("--symbols", "INFY", "--now", NOW)
        self.assertEqual(code, 1, out)
        self.assertIn("Nothing new.", out)

    def test_plain_text_on_an_old_console(self):
        code, out = self.run_news("--symbols", "INFY", "M&M", "--now", NOW, "--dry-run")
        self.assertNotIn("\ufffd", out)
        self.assertIn("INFY       Rs 1,098.90 +0.34% vs yesterday's close Rs 1,095.20", out)
        self.assertIn("IST", out)

    def test_results_meeting_is_remembered_and_flagged(self):
        code, doc = self.items("--symbols", "UTIAMC", "--now", NOW, "--no-headlines")
        self.assertEqual(doc["results_ahead"], [])            # 34 days away: stored, not flagged
        with open(os.path.join(self.dir, "trader", "state", "news.json"), encoding="utf-8") as fh:
            state = json.load(fh)
        self.assertEqual(state["meetings"]["UTIAMC"], {"2027-01-21": ["Financial Results/Other business matters"]})
        code, out = self.run_news("--symbols", "UTIAMC", "--now", "2027-01-18 09:00", "--no-headlines", "--dry-run")
        self.assertIn("RESULTS in 3 days: board meets 2027-01-21 (UTIAMC)", out)
        code, out = self.run_news("--symbols", "UTIAMC", "--now", "2027-01-22 09:00", "--no-headlines", "--dry-run")
        self.assertNotIn("RESULTS", out)                      # a past meeting is dropped


class Helpers(unittest.TestCase):
    def setUp(self):
        self.m = load("nse-news", "news")

    def test_names(self):
        self.assertEqual(self.m.norm_name("The Federal Bank  Limited"), "federal bank")
        self.assertEqual(self.m.norm_name("L&T Finance Ltd."), "l and t finance")
        self.assertEqual(self.m.short_name("Mahindra & Mahindra Limited"), "Mahindra & Mahindra")

    def test_ist(self):
        utc = self.m.ist_text_to_utc("18-Dec-2026 21:38:15")
        self.assertEqual(utc, datetime.datetime(2026, 12, 18, 16, 8, 15, tzinfo=datetime.timezone.utc))
        self.assertEqual(self.m.to_ist(utc), datetime.datetime(2026, 12, 18, 21, 38, 15))

    def test_query(self):
        url = self.m.gnews_url("Infosys Limited", 48)
        self.assertIn("%22Infosys%22%20share%20when%3A2d", url)
        self.assertIn("gl=IN", url)

    def test_symbol_patterns(self):
        self.assertTrue(self.m.relevant("Mahindra names flagship SUV Beacon", "M&M", "Mahindra & Mahindra Limited"))
        self.assertFalse(self.m.relevant("Fed holds rates", "FEDERALBNK", "The Federal Bank Limited"))
        self.assertTrue(self.m.relevant("Federal Bank Q3 profit rises", "FEDERALBNK", "The Federal Bank Limited"))


if __name__ == "__main__":
    unittest.main()
