#!/usr/bin/env python3
"""Daily-setup backtest for nse-scanner: each setup the daily scan flags, on
every trading day of the last N years (default 10), and what the stock did next.
Standard library only. It never places an order.

    python3 backtest_daily.py --nifty50
    python3 backtest_daily.py --symbols INFY TCS "M&M" --years 5
    python3 backtest_daily.py --nifty50 --json trader/backtest-daily.json

How it works:
  - Yahoo's daily bars (SYMBOL.NS, split-adjusted), cached in
    trader/cache/daily/<date>/ for a day.
  - Each day, the scanner's own find_setups() runs on the last 62 closes (what
    the scanner's 3-month fetch gives it), so a signal here is a signal the
    scanner would have shown after that day's close.
  - Then three trades from the NEXT day's open:
      next day   sell at that day's close (a day trade), intraday costs
      5 days     sell at the close 5 trading days after the signal, delivery costs
      10 days    sell at the close 10 trading days after the signal, delivery costs
  - "vs all" is the same trade's return minus the average of every stock in the
    list on the same dates: does the setup pick better stocks than picking at
    random from the list? t is that edge over its spread, counted by DATE (not by
    signal) because signals on one day move together; |t| under 2 is noise.
  - Costs (approximate Zerodha, Rs 50,000 a trade): intraday ~0.11 % round trip;
    delivery ~0.26 % (STT 0.1 % each side, stamp 0.015 %, DP charge, GST).
  - Bad data: a day that closes more than 20 % from the day before (demergers,
    Yahoo glitches) knocks out every signal and trade window that includes it.

Biases to keep in mind: the stocks are TODAY's index members (survivors, which
flatters the absolute returns, less so the "vs all" edge); Yahoo's closes are
not dividend-adjusted; nothing models slippage at the open.
"""

import argparse
import datetime
import gzip
import importlib.util
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scan = _load("nse_scan", os.path.join(HERE, "scan.py"))

NIFTY50_URL = "https://archives.nseindia.com/content/indices/ind_nifty50list.csv"
UA = "Mozilla/5.0 (compatible; nse-backtest/1.0)"
CACHE = os.path.join("trader", "cache", "daily")
LOOKBACK = 62                 # closes in Yahoo's 3mo daily range, what the scanner sees
BAD_MOVE = 0.20
HOLDS = (("next day", 1, "intraday"), ("5 days", 5, "delivery"), ("10 days", 10, "delivery"))
POSITION = 50000.0
COST_PCT = {}


class BTError(Exception):
    pass


def round_trip_pct(kind, value=POSITION):
    """Approximate Zerodha charges for one round trip of `value` rupees, as a percent."""
    txn = 2 * value * 0.00307 / 100
    sebi = 2 * value * 10 / 1e7
    if kind == "intraday":
        brokerage = 2 * min(20.0, value * 0.03 / 100)
        stt, stamp, dp = value * 0.025 / 100, value * 0.003 / 100, 0.0
    else:
        brokerage = 0.0
        stt, stamp, dp = 2 * value * 0.1 / 100, value * 0.015 / 100, 15.34
    gst = 0.18 * (brokerage + txn + sebi + dp)
    return 100 * (brokerage + txn + sebi + stt + stamp + dp + gst) / value


COST_PCT = {k: round_trip_pct(k) for k in ("intraday", "delivery")}


# ---------------------------------------------------------------- data

def nifty50(offline=None):
    import csv
    import io
    if offline:
        with open(os.path.join(offline, "ind_nifty50list.csv"), encoding="utf-8") as fh:
            text = fh.read()
    else:
        req = urllib.request.Request(NIFTY50_URL, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
        except OSError as e:
            raise BTError("could not read NSE's Nifty 50 list: %s" % e)
    syms = [scan.nse_symbol(r["Symbol"]) for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
            if r.get("Symbol")]
    if len(syms) < 40:
        raise BTError("NSE's Nifty 50 list looks wrong (%d symbols)" % len(syms))
    return syms


def fetch(sym, years, offline, today, pause):
    name = "%s-%dy1d.json" % (sym, years)
    if offline:
        for n in (name, name + ".gz"):
            p = os.path.join(offline, n)
            if os.path.exists(p):
                return scan._read_maybe_gz(p)
        raise BTError("no file %s in %s" % (name, offline))
    path = os.path.join(CACHE, today.isoformat(), name + ".gz")
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    time.sleep(pause)
    text = scan.yahoo_get(scan.chart_path(sym, "%dy" % years, "1d"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write(text)
    return text


def daily_bars(text, sym, now_utc):
    """[(date, o, h, l, c)] of complete days with all four prices."""
    doc = json.loads(text) if isinstance(text, str) else text
    res = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res:
        err = (doc.get("chart") or {}).get("error") or {}
        raise BTError("Yahoo has no daily chart for %s (%s)" % (sym, err.get("description", "empty")))
    s = scan.series_from_result(res)
    today = scan.to_ist(now_utc).date()
    out = {}
    for i, ts in enumerate(s["t"]):
        o, h, l, c = (s[k][i] if s[k] else None for k in ("o", "h", "l", "c"))
        if None in (o, h, l, c) or min(o, h, l, c) <= 0:
            continue
        d = scan.ts_to_ist(ts).date()
        if d >= today:
            continue
        out[d] = (d, float(o), float(h), float(l), float(c))
    return [out[d] for d in sorted(out)]


# ---------------------------------------------------------------- the test

def signals_and_trades(bars):
    """Per stock: {date: {"setups": [...], "ret": {hold: pct or None}}} for every day
    with a full lookback, plus the bad-day count."""
    closes = [b[4] for b in bars]
    bad = [i > 0 and abs(closes[i] / closes[i - 1] - 1) > BAD_MOVE for i in range(len(bars))]
    bad_prefix = [0]
    for x in bad:
        bad_prefix.append(bad_prefix[-1] + x)

    def clean(a, b):        # no bad day in bars[a..b]
        return bad_prefix[b + 1] - bad_prefix[a] == 0

    days = {}
    for t in range(LOOKBACK - 1, len(bars)):
        if not clean(t - LOOKBACK + 1, t):
            continue
        tags, _ = scan.find_setups(closes[t - LOOKBACK + 1:t + 1])
        rets = {}
        for label, n, _kind in HOLDS:
            e, x = t + 1, t + n
            if x < len(bars) and clean(e, x):
                rets[label] = 100 * (bars[x][4] / bars[e][1] - 1)
        if rets:
            days[bars[t][0]] = {"setups": tags, "ret": rets}
    return days, sum(bad)


def newey_west_t(x, lags):
    """t of the mean of x (in date order), allowing for the overlap of multi-day
    holds: Newey-West with Bartlett weights over `lags` neighbours."""
    n = len(x)
    if n < 3:
        return None
    m = statistics.mean(x)
    d = [v - m for v in x]
    var = sum(v * v for v in d) / n
    for k in range(1, min(lags, n - 1) + 1):
        var += 2 * (1 - k / (lags + 1.0)) * sum(d[i] * d[i - k] for i in range(k, n)) / n
    return m / math.sqrt(var / n) if var > 0 else None


def evaluate(per_stock, start):
    """Per setup and hold: count, avg return, win rate after costs, edge vs all, t, per year."""
    base = {}                    # (date, hold) -> mean return of every stock that day
    for days in per_stock.values():
        for d, x in days.items():
            if d < start:
                continue
            for h, r in x["ret"].items():
                base.setdefault((d, h), []).append(r)
    base = {k: statistics.mean(v) for k, v in base.items()}
    out = {}
    for key, label in scan.SETUPS + [("any day", "every stock, every day")]:
        res = {}
        for hold, _n, kind in HOLDS:
            rets, by_date, years = [], {}, {}
            for days in per_stock.values():
                for d, x in days.items():
                    if d < start or hold not in x["ret"] or (key != "any day" and key not in x["setups"]):
                        continue
                    r = x["ret"][hold]
                    rets.append(r)
                    ex = r - base[(d, hold)]
                    by_date.setdefault(d, []).append(ex)
                    years.setdefault(d.year, []).append(ex)
            if not rets:
                res[hold] = {"n": 0}
                continue
            date_ex = [statistics.mean(by_date[d]) for d in sorted(by_date)]
            edge = statistics.mean(date_ex)
            cost = COST_PCT[kind]
            res[hold] = {
                "n": len(rets), "dates": len(by_date), "avg": statistics.mean(rets),
                "avg_net": statistics.mean(rets) - cost, "median": statistics.median(rets),
                "win_net": sum(1 for r in rets if r > cost) / len(rets),
                "edge": edge, "t": newey_west_t(date_ex, _n - 1),
                "by_year": {y: (len(v), statistics.mean(v)) for y, v in sorted(years.items())},
                "cost": cost}
        out[key] = {"label": label, "holds": res}
    return out


def fmt(v, w=6, p=2, sign=True):
    if v is None or v != v:
        return " " * (w - 1) + "-"
    return ("%+*.*f" if sign else "%*.*f") % (w, p, v)


def report(results, years_seen):
    print("%-30s %s" % ("", "".join("%-40s" % h for h, _, _ in HOLDS)))
    print("%-30s %s" % ("setup", "".join("%-40s" % "  trades  avg net  win  vs all    t" for _ in HOLDS)))
    for key, v in results.items():
        cells = []
        for h, _, _ in HOLDS:
            r = v["holds"][h]
            if not r["n"]:
                cells.append("%-40s" % "  none")
                continue
            t = "" if key == "any day" else fmt(r["t"], 5, 1)
            edge = "" if key == "any day" else fmt(r["edge"], 6)
            cells.append("%-40s" % ("%8s %6s%% %3.0f%% %6s%% %5s" % (
                "{:,}".format(r["n"]), fmt(r["avg_net"], 6), 100 * r["win_net"], edge, t)).replace("  %", "   "))
        print("%-30s %s" % (v["label"], "".join(cells)))
    print("")
    print("Edge vs all by year, 5-day hold (percent; trades in brackets):")
    print("%-30s %s" % ("setup", "".join("%13d" % y for y in years_seen)))
    for key, v in results.items():
        if key == "any day":
            continue
        by = v["holds"]["5 days"].get("by_year", {})
        print("%-30s %s" % (v["label"], "".join(
            "%13s" % ("%+.2f (%d)" % (by[y][1], by[y][0]) if y in by else "-") for y in years_seen)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Backtest nse-scanner's daily setups over years of daily bars.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--nifty50", action="store_true")
    g.add_argument("--symbols", nargs="+")
    ap.add_argument("--years", type=int, default=10, choices=[1, 2, 5, 10])
    ap.add_argument("--offline", metavar="DIR", help="<SYM>-<N>y1d.json(.gz) and ind_nifty50list.csv")
    ap.add_argument("--now", help='pretend it is this time ("2026-12-19 10:00" IST)')
    ap.add_argument("--pause", type=float, default=0.4)
    ap.add_argument("--json", metavar="FILE")
    a = ap.parse_args(argv)
    try:
        now = scan.parse_now(a.now)
        today = scan.to_ist(now).date()
        syms = nifty50(a.offline) if a.nifty50 else [scan.nse_symbol(s) for s in a.symbols]
        per_stock, skipped, bad_days, first = {}, [], 0, {}
        for i, s in enumerate(syms):
            try:
                bars = daily_bars(fetch(s, a.years, a.offline, today, a.pause if i else 0), s, now)
            except (BTError, scan.ScanError, ValueError) as e:
                skipped.append("%s (%s)" % (s, e))
                continue
            if len(bars) < LOOKBACK + 20:
                skipped.append("%s (only %d days)" % (s, len(bars)))
                continue
            per_stock[s], nbad = signals_and_trades(bars)
            bad_days += nbad
            first[s] = bars[0][0]
            if sys.stderr.isatty():
                print("\r%d of %d charts..." % (i + 1, len(syms)), end="", file=sys.stderr)
        if sys.stderr.isatty():
            print("\r" + " " * 30 + "\r", end="", file=sys.stderr)
        if not per_stock:
            raise BTError("no usable charts")
        start = min(d for v in per_stock.values() for d in v)
        end = max(d for v in per_stock.values() for d in v)
        short = sorted(s for s, d in first.items() if (d - start).days > 200)
        results = evaluate(per_stock, start)
        years_seen = sorted({d.year for v in per_stock.values() for d in v})
        print("Daily-setup backtest: %d of %d stocks, signals %s to %s, the scanner's rules on its 62-close window."
              % (len(per_stock), len(syms), start, end))
        print("Buy at the next day's open. avg net = average return after costs (intraday %.2f %%, delivery %.2f %%);"
              % (COST_PCT["intraday"], COST_PCT["delivery"]))
        print("win = share of trades that beat costs; vs all = edge over the average stock in the list on the same "
              "dates;")
        print("t counts dates, not trades, and allows for overlapping holds (|t| under 2 is noise).")
        if short:
            print("Listed or on Yahoo later than the rest: " + ", ".join(short))
        if bad_days:
            print("Left out: %d day(s) that moved over 20 %% from the day before (demergers or bad data), with every "
                  "window touching them." % bad_days)
        if skipped:
            print("Skipped: " + "; ".join(skipped))
        print("")
        report(results, years_seen)
        print("")
        print("Today's index members only (survivors). Past edges fade and costs vary by broker. "
              "Not financial advice.")
        if a.json:
            def plain(o):
                if isinstance(o, dict):
                    return {str(k): plain(v) for k, v in o.items()}
                if isinstance(o, (list, tuple)):
                    return [plain(v) for v in o]
                return o
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(plain({"symbols": sorted(per_stock), "skipped": skipped, "start": str(start),
                                 "end": str(end), "costs_pct": COST_PCT, "results": results}), fh, indent=1)
        return 0
    except (BTError, scan.ScanError) as e:
        print("backtest_daily: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
