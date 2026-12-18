"""NSE port: the seven nse-* tools, offline, on real NSE data from Fri 2026-12-18.

Fixtures (tests/fixtures/nse): Yahoo 5-minute charts for that day, INFY's 60
days of 5-minute bars to that day, and an excerpt of NSE's EQUITY_L.csv.
"""

import datetime
import json
import statistics
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

from _load import ROOT, load

FIX = os.path.join(ROOT, "tests", "fixtures", "nse")
CHARTS = os.path.join(FIX, "charts-2026-12-18")
NOW = "2026-12-18 10:15"


def tool(folder, script):
    return os.path.join(ROOT, folder, script)


class Workdir(unittest.TestCase):
    """Each test runs the tools as a user would, in an empty project folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nse-test-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_tool(self, folder, script, *args):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        p = subprocess.run([sys.executable, "-I", tool(folder, script)] + list(args), cwd=self.dir,
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=300)
        return p.returncode, p.stdout + p.stderr

    def read(self, rel):
        with open(os.path.join(self.dir, rel), encoding="utf-8") as fh:
            return json.load(fh)

    def write(self, rel, doc):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def config(self, **over):
        with open(tool("nse-budget", "config.example.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg.update(over)
        self.write("trader/config.json", cfg)

    def infy_plan(self):
        code, out = self.run_tool("nse-entry", "entry.py", "check", "INFY", "--offline", CHARTS, "--now", NOW, "--write")
        self.assertEqual(code, 0, out)
        code, out = self.run_tool("nse-exit", "exit.py", "plan", "--write", "--now", NOW)
        self.assertEqual(code, 0, out)


# ---------------------------------------------------------------- the clock and calendar

class Calendar(unittest.TestCase):
    def setUp(self):
        self.m = load("nse-alerts", "alerts")

    def test_ist_is_utc_plus_530_all_year(self):
        for month in (1, 7):
            utc = datetime.datetime(2026, month, 5, 3, 45)
            self.assertEqual(self.m.to_ist(utc), datetime.datetime(2026, month, 5, 9, 15))
            self.assertEqual(self.m.ist_to_utc(datetime.datetime(2026, month, 5, 9, 15)), utc)

    def test_session_is_915_to_1530(self):
        self.assertEqual(self.m.session(datetime.date(2026, 12, 18)),
                         (datetime.time(9, 15), datetime.time(15, 30)))

    def test_nse_holidays_2026(self):
        for d, name in [("2026-01-15", "Municipal"), ("2026-01-26", "Republic Day"), ("2026-03-03", "Holi"),
                        ("2026-11-10", "Diwali"), ("2026-12-25", "Christmas")]:
            ok, why = self.m.trading_day(datetime.date.fromisoformat(d))
            self.assertFalse(ok, d)
            self.assertIn("NSE holiday", why)
            self.assertIn(name, why)
        self.assertEqual(len(self.m.NSE_HOLIDAYS), 16)
        self.assertTrue(self.m.trading_day(datetime.date(2026, 12, 18))[0])
        self.assertEqual(self.m.trading_day(datetime.date(2026, 12, 19)), (False, "weekend"))

    def test_same_calendar_in_every_tool(self):
        for folder, name in [("nse-scanner", "scan"), ("nse-entry", "entry"), ("nse-exit", "exit"),
                             ("nse-risk", "check")]:
            m = load(folder, name)
            self.assertEqual(m.NSE_HOLIDAYS, self.m.NSE_HOLIDAYS, folder)
            self.assertEqual((m.OPEN, m.CLOSE), (datetime.time(9, 15), datetime.time(15, 30)), folder)
        tm = load("nse-timemachine", "timemachine")
        self.assertEqual((tm.OPEN_MIN, tm.CLOSE_MIN, tm.SESSION_BARS), (555, 930, 75))


class HolidayFile(Workdir):
    def test_holidays_json_adds_a_year(self):
        code, out = self.run_tool("nse-alerts", "alerts.py", "clock", "--now", "2027-01-26 10:15")
        self.assertIn("NSE OPEN", out)
        self.assertIn("Holiday list covers 2026 only", out)
        self.write("trader/holidays.json", {"2027-01-26": "Republic Day"})
        code, out = self.run_tool("nse-alerts", "alerts.py", "clock", "--now", "2027-01-26 10:15")
        self.assertIn("NSE closed, NSE holiday: Republic Day", out)
        self.assertNotIn("covers 2026 only", out)


# ---------------------------------------------------------------- symbols and ticks

class Symbols(unittest.TestCase):
    def test_plain_nse_symbols_and_yahoo(self):
        scan = load("nse-scanner", "scan")
        self.assertEqual(scan.nse_symbol(" reliance.ns "), "RELIANCE")
        self.assertEqual(scan.to_yahoo("M&M"), "M%26M.NS")
        self.assertEqual(scan.to_yahoo("BAJAJ-AUTO"), "BAJAJ-AUTO.NS")
        entry = load("nse-entry", "entry")
        self.assertEqual(entry.yahoo_symbol("m&m"), "M&M.NS")
        self.assertIn("/M%26M.NS?", entry.chart_path("M&M", "1d", "5m"))
        risk = load("nse-risk", "check")
        for ok in ("INFY", "M&M", "BAJAJ-AUTO", "3MINDIA"):
            self.assertTrue(risk.TICKER.match(ok), ok)
        self.assertFalse(risk.TICKER.match("INFY.NS"))


class Ticks(unittest.TestCase):
    def setUp(self):
        self.m = load("nse-exit", "exit")

    def test_tick_bands_read_at_125_percent(self):
        cases = [("100", "0.01"), ("199.99", "0.01"), ("200", "0.05"), ("700", "0.05"), ("1104.50", "0.10"),
                 ("3900", "0.10"), ("4000", "0.50"), ("9000", "1.00"), ("16000", "5.00")]
        for price, tick in cases:
            self.assertEqual(self.m.nse_tick(Decimal(price)), Decimal(tick), price)

    def test_stop_rounds_down_target_rounds_up(self):
        c = self.m.compute(Decimal("1104.50"), "or_mid", None, "r", Decimal("2"),
                           or_high=Decimal("1103.50"), or_low=Decimal("1088.20"))
        self.assertEqual((c["stop"], c["target"], c["risk"], c["tick"]),
                         (Decimal("1095.80"), Decimal("1121.90"), Decimal("8.70"), Decimal("0.10")))
        self.assertEqual(c["stop"] % c["tick"], 0)
        self.assertEqual(c["target"] % c["tick"], 0)


# ---------------------------------------------------------------- the tools, end to end

class Scanner(Workdir):
    def test_universe_keeps_eq_series(self):
        code, out = self.run_tool("nse-scanner", "scan.py", "universe", "--offline", os.path.join(FIX, "universe"))
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.dir, "trader", "universe.txt"), encoding="utf-8") as fh:
            syms = [ln.split("|")[0] for ln in fh.read().splitlines()]
        self.assertEqual(syms, ["3MINDIA", "BAJAJ-AUTO", "INFY", "M&M", "RELIANCE", "TCS"])
        self.assertIn("2 series BE (no intraday)", out)

    def test_orb_scan_at_1015(self):
        code, out = self.run_tool("nse-scanner", "scan.py", "orb", "--offline", CHARTS, "--now", NOW, "--min-price", "0")
        self.assertEqual(code, 0, out)
        hits = {h["symbol"]: h for h in self.read("trader/watchlist.json")["hits"]}
        self.assertEqual(sorted(hits), ["INFY", "KOTAKBANK", "TCS"])
        self.assertIn("9:40 AM  INFY   Rs 1,104.50  range 1,088.20 to 1,103.50", out)

    def test_orb_scan_before_the_range_is_done(self):
        code, out = self.run_tool("nse-scanner", "scan.py", "orb", "--offline", CHARTS, "--now", "2026-12-18 09:25")
        self.assertEqual(code, 1, out)


class EntryExit(Workdir):
    def test_infy_triggers_at_940(self):
        code, out = self.run_tool("nse-entry", "entry.py", "check", "INFY", "--offline", CHARTS, "--now", NOW, "--write")
        self.assertEqual(code, 0, out)
        e = self.read("trader/entry.json")
        self.assertEqual((e["status"], e["price"]), ("triggered", 1104.5))
        self.assertIn("Opening range 9:15-9:30: high Rs 1103.50, low Rs 1088.20", out)

    def test_waiting_while_the_range_forms(self):
        code, out = self.run_tool("nse-entry", "entry.py", "check", "INFY", "--offline", CHARTS, "--now", "2026-12-18 09:22")
        self.assertEqual(code, 1, out)
        self.assertIn("RANGE FORMING", out)

    def test_symbol_with_ampersand(self):
        code, out = self.run_tool("nse-entry", "entry.py", "check", "M&M", "--offline", CHARTS, "--now", NOW)
        self.assertIn("M&M.NS", out)
        self.assertNotIn("error", out.lower())

    def test_plan_has_ticks_and_flat_by_1510(self):
        self.infy_plan()
        p = self.read("trader/plan.json")
        self.assertEqual((p["entry"], p["stop"], p["target"], p["tick"], p["flat_by"]),
                         (1104.5, 1095.8, 1121.9, 0.1, "15:10"))


class TimeMachine(Workdir):
    def test_replays_to_flat_by_with_filled_bars(self):
        self.infy_plan()
        code, out = self.run_tool("nse-timemachine", "timemachine.py", "run", "--offline", FIX, "--now", NOW, "--write")
        self.assertEqual(code, 0, out)
        self.assertIn("9:40 AM to 3:10 PM (66 five-minute bars), seed 19", out)
        self.assertIn("last 59 full sessions", out)
        doc = self.read("trader/timemachine.json")
        mc = doc["mc"]
        self.assertEqual(mc["until"], "15:10")
        self.assertEqual((round(mc["p_target"], 3), round(mc["p_stop"], 3), round(mc["p_neither"], 3)),
                         (0.117, 0.587, 0.296))
        self.assertGreater(doc["data"]["filled_bars"], 0)

    def test_filled_session_is_flat_and_marked(self):
        tm = load("nse-timemachine", "timemachine")
        bar = {"date": "2026-12-01", "o": 1, "h": 1, "l": 1, "c": 100.0, "v": 1}
        day = {i: dict(bar, slot=i) for i in range(tm.SESSION_BARS) if i not in (72, 73, 74)}
        full, short = tm.full_sessions({"2026-12-01": day}, "2026-12-18")
        self.assertEqual(short, [])
        self.assertTrue(full[0][1][74]["filled"])
        self.assertEqual(full[0][1][74]["c"], 100.0)
        many = {i: dict(bar, slot=i) for i in range(60)}
        full, short = tm.full_sessions({"2026-12-02": many}, "2026-12-18")
        self.assertEqual((full, short), ([], [{"date": "2026-12-02", "bars": 60}]))


class BudgetRisk(Workdir):
    def setUp(self):
        super().setUp()
        self.infy_plan()
        self.config()
        self.write("trader/portfolio.json", {"cash": 100000, "positions": []})

    def size(self):
        code, out = self.run_tool("nse-budget", "size.py", "--write", "--now", NOW)
        self.assertEqual(code, 0, out)
        return out

    def test_sized_to_rs_500_max_loss(self):
        out = self.size()
        self.assertIn("57 shares of INFY = Rs 62,956.50", out)
        self.assertIn("Max loss at the stop: 57 x 8.70 = Rs 495.90", out)
        order = self.read("trader/orders.json")["orders"][0]
        self.assertEqual((order["qty"], order["stop_loss_stop_price"], order["take_profit_limit_price"]),
                         ("57", "1095.80", "1121.90"))

    def test_pass_in_the_window(self):
        self.size()
        code, out = self.run_tool("nse-risk", "check.py", "--now", NOW)
        self.assertEqual(code, 0, out)
        self.assertIn("max loss Rs 495.90 (limit Rs 500)", out)

    def test_blocked_after_1445_and_on_a_holiday(self):
        self.size()
        code, out = self.run_tool("nse-risk", "check.py", "--now", "2026-12-18 15:00", "--no-write")
        self.assertEqual(code, 1, out)
        code, out = self.run_tool("nse-risk", "check.py", "--now", "2026-12-25 10:15", "--no-write")
        self.assertEqual(code, 1, out)
        self.assertIn("NSE holiday: Christmas", out)

    def test_blocked_over_max_loss(self):
        self.config(max_loss_per_trade_inr=300)
        self.size()
        self.config(max_loss_per_trade_inr=100)
        code, out = self.run_tool("nse-risk", "check.py", "--now", NOW, "--no-write")
        self.assertEqual(code, 1, out)


class Alerts(Workdir):
    def test_plan_becomes_three_alerts(self):
        self.infy_plan()
        code, out = self.run_tool("nse-alerts", "alerts.py", "add", "--from-plan")
        self.assertEqual(code, 0, out)
        rules = {r["id"]: r for r in self.read("trader/alerts.json")["rules"]}
        self.assertEqual(rules["infy-flat-by"]["at"], "15:10")
        self.assertEqual(rules["infy-plan-stop"]["price"], 1095.8)

    def test_clock(self):
        code, out = self.run_tool("nse-alerts", "alerts.py", "clock", "--now", "2026-12-25 10:15")
        self.assertIn("NSE closed, NSE holiday: Christmas", out)
        self.assertIn("Next open: 2026-12-28 09:15 IST", out)


class Backtest(Workdir):
    def test_infy_orb_after_costs(self):
        code, out = self.run_tool("nse-timemachine", "backtest.py", "--symbols", "INFY", "--offline", FIX,
                                  "--now", "2026-12-18 21:00", "--json", "bt.json")
        self.assertEqual(code, 0, out)
        self.assertIn("59 sessions (2026-09-22 to 2026-12-17)", out)
        doc = self.read("bt.json")
        trades = doc["results"][0]["trades"]
        self.assertEqual(len(trades), 30)
        for t in trades:
            self.assertGreaterEqual(t["time"], "09:35")
            self.assertLessEqual(t["time"], "14:45")
            self.assertLessEqual(t["qty"] * (t["entry"] - t["stop"]), 500.0001)
            self.assertLess(t["net"], t["gross"])
        self.assertEqual(trades[0]["costs"], 73.49)          # checked by hand, see the README

    def test_costs(self):
        bt = load("nse-timemachine", "backtest")
        # 74 x 1005.30 bought, sold at 1000.20: brokerage 2 x 0.03% (under Rs 20), STT, txn, SEBI, stamp, GST
        self.assertAlmostEqual(bt.costs(74, 1005.30, 1000.20), 73.49, places=2)
        self.assertEqual(bt.costs(100, 1000, 1000) > bt.costs(10, 1000, 1000), True)
        self.assertEqual(bt.floor_tick(1095.85, 0.10), 1095.8)
        self.assertEqual(bt.ceil_tick(1121.81, 0.10), 1121.9)


class DailyBacktest(unittest.TestCase):
    def setUp(self):
        self.b = load("nse-scanner", "backtest_daily")

    def bars(self, closes):
        d0 = datetime.date(2025, 1, 1)
        return [(d0 + datetime.timedelta(days=i), c * 0.99, c * 1.01, c * 0.98, c) for i, c in enumerate(closes)]

    def test_breakout_signal_and_trades(self):
        closes = [100.0 + (i % 5) * 0.1 for i in range(70)] + [110.0] + [111.0] * 12
        days, bad = self.b.signals_and_trades(self.bars(closes))
        self.assertEqual(bad, 0)
        sig = self.bars(closes)[70][0]
        self.assertIn("breakout_20d", days[sig]["setups"])
        # buy at the next open (111 x 0.99), sell at its close (111)
        self.assertAlmostEqual(days[sig]["ret"]["next day"], 100 * (111 / (111 * 0.99) - 1), places=6)
        self.assertAlmostEqual(days[sig]["ret"]["10 days"], 100 * (111 / (111 * 0.99) - 1), places=6)

    def test_bad_day_knocks_out_windows(self):
        closes = [100.0] * 70 + [50.0] + [50.0] * 70     # a demerger-style halving
        days, bad = self.b.signals_and_trades(self.bars(closes))
        self.assertEqual(bad, 1)
        d = [x[0] for x in self.bars(closes)]
        self.assertNotIn(d[70], days)                    # its own lookback has the bad day
        self.assertNotIn(d[69 + 61], days)               # still inside the 62-close lookback
        self.assertIn(d[70 + 62], days)
        self.assertNotIn("next day", days.get(d[69], {"ret": {}})["ret"])

    def test_costs(self):
        self.assertAlmostEqual(self.b.COST_PCT["intraday"], 0.1063, places=3)
        self.assertAlmostEqual(self.b.COST_PCT["delivery"], 0.2587, places=3)

    def test_newey_west(self):
        self.assertIsNone(self.b.newey_west_t([1.0, 2.0], 0))
        x = [0.5, -0.2, 0.3, 0.1, 0.4, -0.1, 0.2, 0.0]
        plain = statistics.mean(x) / (statistics.pstdev(x) / math.sqrt(len(x)))
        self.assertAlmostEqual(self.b.newey_west_t(x, 0), plain, places=9)


class SkillFiles(unittest.TestCase):
    NSE = ["nse-scanner", "nse-news", "nse-entry", "nse-exit", "nse-timemachine", "nse-budget", "nse-risk",
           "nse-alerts"]

    def test_frontmatter_and_safety(self):
        for s in self.NSE:
            with open(os.path.join(ROOT, s, "SKILL.md"), encoding="utf-8") as fh:
                text = fh.read()
            self.assertTrue(text.startswith("---\nname: %s\n" % s), s)
            low = " ".join(text.lower().split())
            self.assertIn("not financial advice", low, s)
            self.assertIn("nothing in this pack places an order", low, s)
            for us in ("TSLA", "NYSE", "New York", "$"):
                self.assertNotIn(us, text.replace("${CLAUDE_SKILL_DIR}", ""), "%s mentions %s" % (s, us))


if __name__ == "__main__":
    unittest.main()
