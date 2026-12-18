#!/usr/bin/env python3
"""ORB backtest for nse-timemachine: the opening-range breakout rule on many NSE
stocks over the last ~60 days of 5-minute bars, after Indian intraday costs.
Standard library only. It never places an order.

    python3 backtest.py --nifty50                         # NSE's Nifty 50 list
    python3 backtest.py --symbols INFY TCS "M&M"
    python3 backtest.py --nifty50 --stop or-mid --target 2 --detail
    python3 backtest.py --nifty50 --grid                  # stop x target variants, side by side

The rule, per stock and session (the same one /nse-entry and /nse-exit use):
  - opening range: the 9:15, 9:20 and 9:25 bars (--or-minutes 15)
  - entry: the close of the first 5-minute bar after the range that CLOSES above
    the range high, if that bar closes no later than --no-entries-after (14:45)
  - stop: the range midpoint (or-mid) or the range low (or-low), rounded down to
    NSE's tick; target: --target R times the risk, rounded up to the tick
  - exit: stop or target, bar by bar, the stop checked first in a bar that
    touches both (conservative); a bar that opens through the stop fills at its
    open; anything still open goes out at the close of the bar ending --flat-by (15:10)
  - size: whole shares so the loss at the stop is at most --max-loss (Rs 500),
    no more than --max-order (Rs 75,000) of stock
  - costs (approximate Zerodha intraday, both legs): brokerage the lower of Rs 20
    and 0.03% an order, STT 0.025% on the sell, NSE transaction 0.00307%, SEBI
    Rs 10 a crore, stamp duty 0.003% on the buy, GST 18% on brokerage +
    transaction + SEBI. Check your broker's charges page; edit COSTS below.

"Every signal" takes every trigger on every stock. "3 a day" takes only the
day's first three triggers (by time), the way a max_trades_per_day of 3 would.

Data: Yahoo's 60-day 5-minute bars (SYMBOL.NS), cached in trader/cache/bars/
for a day so a re-run does not fetch again. Sessions with a few empty Yahoo
bars are filled flat, as in the Time Machine. Today is left out.

A backtest on ~60 sessions is a small sample from one market mood. Trying many
variants and keeping the best one fits the past, not the future.
"""

import argparse
import csv
import datetime
import gzip
import importlib.util
import io
import json
import math
import os
import statistics
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("nse_timemachine", os.path.join(HERE, "timemachine.py"))
tm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tm)

NIFTY50_URL = "https://archives.nseindia.com/content/indices/ind_nifty50list.csv"
UA = "Mozilla/5.0 (compatible; nse-backtest/1.0)"
CACHE = os.path.join("trader", "cache", "bars")
COSTS = {"brokerage_pct": 0.03, "brokerage_cap": 20.0, "stt_sell_pct": 0.025, "txn_pct": 0.00307,
         "sebi_per_crore": 10.0, "stamp_buy_pct": 0.003, "gst_pct": 18.0}
TICK_BANDS = ((250, 0.01), (1000, 0.05), (5000, 0.10), (10000, 0.50), (20000, 1.00))


class BTError(Exception):
    pass


# ---------------------------------------------------------------- pieces

def nse_tick(price):
    p = price * 1.25          # same safety margin as nse-exit
    for limit, tick in TICK_BANDS:
        if p < limit:
            return tick
    return 5.0


def floor_tick(x, tick):
    return round(math.floor(round(x / tick, 6)) * tick, 2)


def ceil_tick(x, tick):
    return round(math.ceil(round(x / tick, 6)) * tick, 2)


def costs(qty, buy, sell, c=COSTS):
    """Rupees of charges for one intraday round trip (buy then sell)."""
    bv, sv = qty * buy, qty * sell
    brokerage = min(c["brokerage_cap"], bv * c["brokerage_pct"] / 100) + \
        min(c["brokerage_cap"], sv * c["brokerage_pct"] / 100)
    txn = (bv + sv) * c["txn_pct"] / 100
    sebi = (bv + sv) * c["sebi_per_crore"] / 1e7
    stt = sv * c["stt_sell_pct"] / 100
    stamp = bv * c["stamp_buy_pct"] / 100
    gst = (brokerage + txn + sebi) * c["gst_pct"] / 100
    return brokerage + txn + sebi + stt + stamp + gst


def slot_of(hhmm):
    """'14:45' -> the index of the bar that CLOSES then (it starts 5 minutes earlier)."""
    return (tm.parse_clock(hhmm, hhmm) - tm.OPEN_MIN) // 5 - 1


def trade_day(sym, d, D, rule):
    """One session (a full list of 75 bars) -> a trade dict or None."""
    n = rule["or_minutes"] // 5
    oh, ol = tm.opening_range(D, n)
    last_entry, last = rule["entry_slot"], rule["flat_slot"]
    k = next((i for i in range(n, last_entry + 1) if D[i]["c"] > oh), None)
    if k is None:
        return None
    e = D[k]["c"]
    tick = nse_tick(e)
    raw_stop = (oh + ol) / 2 if rule["stop"] == "or-mid" else ol
    s = floor_tick(raw_stop, tick)
    risk = e - s
    if risk <= 0 or risk < e * 0.0005:      # nse-exit refuses a stop inside the spread's noise
        return None
    t = ceil_tick(e + rule["target"] * risk, tick)
    qty = int(min(rule["max_loss"] // risk, rule["max_order"] // e))
    if qty < 1:
        return None
    out, px = "close", D[last]["c"]
    for b in D[k + 1:last + 1]:
        if b["o"] <= s:                         # opened through the stop: fills at the open
            out, px = "stop", b["o"]
            break
        if b["l"] <= s:
            out, px = "stop", s
            break
        if b["h"] >= t:
            out, px = "target", t
            break
    gross = qty * (px - e)
    cost = costs(qty, e, px)
    return {"symbol": sym, "date": d, "time": tm.clock24(tm.OPEN_MIN + 5 * (k + 1)), "entry": round(e, 2),
            "stop": s, "target": t, "qty": qty, "exit": round(px, 2), "outcome": out,
            "gross": round(gross, 2), "costs": round(cost, 2), "net": round(gross - cost, 2),
            "R_gross": round(gross / (qty * risk), 3), "R_net": round((gross - cost) / (qty * risk), 3)}


# ---------------------------------------------------------------- data

def nifty50(offline=None):
    if offline:
        path = os.path.join(offline, "ind_nifty50list.csv")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    else:
        req = urllib.request.Request(NIFTY50_URL, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8", "replace")
        except OSError as e:
            raise BTError("could not read NSE's Nifty 50 list: %s" % e)
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    syms = [tm.nse_symbol(r.get("Symbol")) for r in rows if r.get("Symbol")]
    if len(syms) < 40:
        raise BTError("NSE's Nifty 50 list looks wrong (%d symbols)" % len(syms))
    return syms


def bars_text(sym, offline, today, pause):
    """60 days of 5-minute bars: offline file, today's cache, or Yahoo (then cached)."""
    name = "%s-60d5m.json.gz" % sym
    if offline:
        return tm.read_offline(offline, sym)
    path = os.path.join(CACHE, today.isoformat(), name)
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    time.sleep(pause)
    text = tm.fetch_chart(sym)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write(text)
    return text


def sessions_for(sym, text, now_utc, today):
    result = tm.chart_result(text, sym)
    meta, bars, _ = tm.parse_bars(result, now_utc)
    full, short = tm.full_sessions(tm.split_sessions(bars), today.isoformat())
    return full, short


# ---------------------------------------------------------------- the run

def run_rule(data, rule):
    trades = []
    for sym, sessions in data.items():
        for d, D in sessions:
            t = trade_day(sym, d, D, rule)
            if t:
                trades.append(t)
    trades.sort(key=lambda x: (x["date"], x["time"], x["symbol"]))
    return trades


def first_n_a_day(trades, n):
    out, count = [], {}
    for t in trades:
        if count.get(t["date"], 0) < n:
            out.append(t)
            count[t["date"]] = count.get(t["date"], 0) + 1
    return out


def stats(trades):
    if not trades:
        return {"trades": 0}
    by_day = {}
    for t in trades:
        by_day[t["date"]] = by_day.get(t["date"], 0.0) + t["net"]
    eq = peak = dd = 0.0
    for d in sorted(by_day):
        eq += by_day[d]
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    return {"trades": len(trades),
            "target": sum(1 for t in trades if t["outcome"] == "target"),
            "stop": sum(1 for t in trades if t["outcome"] == "stop"),
            "close": sum(1 for t in trades if t["outcome"] == "close"),
            "win_rate": sum(1 for t in trades if t["net"] > 0) / len(trades),
            "avg_R_gross": statistics.mean(t["R_gross"] for t in trades),
            "avg_R_net": statistics.mean(t["R_net"] for t in trades),
            "net": sum(t["net"] for t in trades), "costs": sum(t["costs"] for t in trades),
            "days": len(by_day), "green_days": sum(1 for v in by_day.values() if v > 0),
            "max_drawdown": dd}


def rs(x):
    return ("-Rs " if x < 0 else "Rs ") + "{:,.0f}".format(abs(x))


def line(label, s):
    if not s["trades"]:
        return "%-22s no trades" % label
    return ("%-22s %4d trades  %3d target %3d stop %3d close  win %4.1f%%  avg R %+.3f gross %+.3f net  "
            "net %s (costs %s)  worst drawdown %s" % (
                label, s["trades"], s["target"], s["stop"], s["close"], 100 * s["win_rate"],
                s["avg_R_gross"], s["avg_R_net"], rs(s["net"]), rs(s["costs"]), rs(s["max_drawdown"])))


def main(argv=None):
    ap = argparse.ArgumentParser(description="ORB backtest on NSE stocks, last ~60 days, after costs.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--nifty50", action="store_true", help="NSE's current Nifty 50 list")
    g.add_argument("--symbols", nargs="+")
    ap.add_argument("--stop", choices=["or-mid", "or-low"], default="or-mid")
    ap.add_argument("--target", type=float, default=2.0, help="target in R (default 2)")
    ap.add_argument("--grid", action="store_true", help="or-mid/or-low x 1, 1.5, 2R side by side")
    ap.add_argument("--or-minutes", type=int, default=15)
    ap.add_argument("--no-entries-after", default="14:45")
    ap.add_argument("--flat-by", default="15:10")
    ap.add_argument("--max-loss", type=float, default=500.0, help="rupees lost at the stop, per trade")
    ap.add_argument("--max-order", type=float, default=75000.0, help="rupees of stock, per trade")
    ap.add_argument("--per-day", type=int, default=3, help="the 'N a day' line (default 3)")
    ap.add_argument("--detail", action="store_true", help="per-stock lines")
    ap.add_argument("--offline", metavar="DIR", help="<SYM>-60d5m.json(.gz) and ind_nifty50list.csv")
    ap.add_argument("--now", help='pretend it is this time ("2026-12-18 21:00" IST)')
    ap.add_argument("--pause", type=float, default=0.4, help="seconds between Yahoo requests")
    ap.add_argument("--json", metavar="FILE", help="also write every trade and the stats here")
    a = ap.parse_args(argv)
    try:
        now = tm.parse_now(a.now)
        today = tm.to_ist(now).date()
        syms = nifty50(a.offline) if a.nifty50 else [tm.nse_symbol(s) for s in a.symbols]
        data, skipped = {}, []
        for i, s in enumerate(syms):
            try:
                full, short = sessions_for(s, bars_text(s, a.offline, today, a.pause if i else 0), now, today)
            except tm.TMError as e:
                skipped.append("%s (%s)" % (s, e))
                continue
            data[s] = full
            if not a.json:
                print("\r%d of %d charts..." % (i + 1, len(syms)), end="", file=sys.stderr)
        print("\r" + " " * 30 + "\r", end="", file=sys.stderr)
        if not data:
            raise BTError("no usable charts")
        days = sorted({d for v in data.values() for d, _ in v})
        base = {"or_minutes": a.or_minutes, "entry_slot": slot_of(a.no_entries_after),
                "flat_slot": slot_of(a.flat_by), "max_loss": a.max_loss, "max_order": a.max_order}
        rules = [(st, tg) for st in ("or-mid", "or-low") for tg in (1.0, 1.5, 2.0)] if a.grid \
            else [(a.stop, a.target)]
        print("ORB backtest: %d of %d stocks, %d sessions (%s to %s), entries 9:%02d to %s IST, flat by %s,"
              % (len(data), len(syms), len(days), days[0], days[-1], 15 + a.or_minutes + 5,
                 a.no_entries_after, a.flat_by))
        print("sized to %s max loss (max order %s), after approximate Zerodha intraday costs."
              % (rs(a.max_loss), rs(a.max_order)))
        if skipped:
            print("Left out: " + "; ".join(skipped))
        print("")
        report = []
        for st, tg in rules:
            rule = dict(base, stop=st, target=tg)
            trades = run_rule(data, rule)
            s_all, s_day = stats(trades), stats(first_n_a_day(trades, a.per_day))
            label = "stop %s, %gR target" % (st, tg)
            print(label)
            print("  " + line("every signal", s_all))
            print("  " + line("%d a day" % a.per_day, s_day))
            report.append({"rule": rule, "every_signal": s_all, "per_day": s_day, "trades": trades})
            if a.detail:
                per = {}
                for t in trades:
                    per.setdefault(t["symbol"], []).append(t)
                rows = sorted(((stats(v), k) for k, v in per.items()), key=lambda x: x[0]["avg_R_net"])
                print("  per stock, worst to best (avg R net):")
                for s, k in rows:
                    print("    %-11s %3d trades  win %4.1f%%  avg R %+.2f  net %s"
                          % (k, s["trades"], 100 * s["win_rate"], s["avg_R_net"], rs(s["net"])))
            print("")
        print("A backtest on %d sessions is a small sample from one market mood. Picking the best variant "
              "fits the past, not the future. Not financial advice." % len(days))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump({"symbols": sorted(data), "skipped": skipped, "sessions": days, "costs": COSTS,
                           "results": report}, fh, indent=1)
        return 0
    except (BTError, tm.TMError) as e:
        print("backtest: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
